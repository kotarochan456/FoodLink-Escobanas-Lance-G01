from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from accounts.models import User
from .forms import FoodListingForm, ListingFilterForm
from .models import FoodListing, ListingStatusHistory, Reservation


def visible_listings(user):
    listings = FoodListing.objects.select_related('donor')
    if user.role == User.Role.ADMIN:
        return listings
    if user.role == User.Role.DONOR:
        return listings.filter(donor=user)
    if user.role == User.Role.RECIPIENT:
        return listings.available()
    raise PermissionDenied


def editable_listing(user, pk, *, for_update=False):
    if user.role not in (User.Role.DONOR, User.Role.ADMIN):
        raise PermissionDenied
    listings = visible_listings(user).filter(
        status=FoodListing.Status.AVAILABLE, reservation__isnull=True)
    if for_update:
        # Keep ownership checks and the mutation under the same row lock.
        listings = listings.select_for_update(of=('self',))
    return get_object_or_404(listings, pk=pk)


@never_cache
@login_required
@require_http_methods(['GET'])
def listing_list(request):
    listings = visible_listings(request.user)
    form = ListingFilterForm(request.GET)
    if form.is_valid():
        query = form.cleaned_data['q']
        if query:
            listings = listings.filter(Q(name__icontains=query) | Q(description__icontains=query))
        if form.cleaned_data['category']:
            listings = listings.filter(category=form.cleaned_data['category'])
        if form.cleaned_data['location']:
            listings = listings.filter(pickup_location__icontains=form.cleaned_data['location'])
    else:
        listings = listings.none()
    page = Paginator(listings, 12).get_page(request.GET.get('page'))
    parameters = request.GET.copy()
    parameters.pop('page', None)
    return render(request, 'listings/list.html', {'page_obj': page, 'filter_form': form,
                                                'filter_query': parameters.urlencode()})


@never_cache
@login_required
@require_http_methods(['GET'])
def listing_detail(request, pk):
    if request.user.role == User.Role.RECIPIENT:
        listings = FoodListing.objects.select_related('donor', 'reservation__recipient').filter(
            Q(pk__in=FoodListing.objects.available().values('pk'))
            | Q(reservation__recipient=request.user))
    else:
        listings = visible_listings(request.user).select_related('reservation__recipient')
    listing = get_object_or_404(listings, pk=pk)
    reservation = getattr(listing, 'reservation', None)
    can_manage = (
        request.user.role == User.Role.ADMIN
        or (request.user.role == User.Role.DONOR and listing.donor_id == request.user.pk)
    ) and listing.status == FoodListing.Status.AVAILABLE and reservation is None
    can_reserve = (
        request.user.role == User.Role.RECIPIENT
        and listing.donor_id != request.user.pk
        and FoodListing.objects.available().filter(pk=listing.pk).exists()
    )
    can_confirm_collection = (
        request.user.role == User.Role.DONOR
        and listing.donor_id == request.user.pk
        and listing.status == FoodListing.Status.RESERVED
        and reservation is not None
        and reservation.collected_at is None
    )
    return render(request, 'listings/detail.html', {
        'listing': listing,
        'reservation': reservation,
        'can_manage': can_manage,
        'can_reserve': can_reserve,
        'can_confirm_collection': can_confirm_collection,
    })


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def listing_create(request):
    if request.user.role != User.Role.DONOR:
        raise PermissionDenied
    form = FoodListingForm(request.POST if request.method == 'POST' else None,
                           initial={'pickup_location': request.user.location})
    if request.method == 'POST' and form.is_valid():
        listing = form.save(commit=False)
        listing.donor = request.user
        listing.save()
        ListingStatusHistory.objects.create(
            listing=listing, previous_status=None, new_status=listing.status, changed_by=request.user)
        messages.success(request, 'Food listing created successfully.')
        return redirect('listings:detail', pk=listing.pk)
    return render(request, 'listings/form.html', {'form': form, 'title': 'Share food'})


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def listing_update(request, pk):
    listing = editable_listing(request.user, pk, for_update=request.method == 'POST')
    form = FoodListingForm(request.POST if request.method == 'POST' else None, instance=listing)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Food listing updated successfully.')
        return redirect('listings:detail', pk=listing.pk)
    return render(request, 'listings/form.html', {'form': form, 'title': 'Edit food listing', 'listing': listing})


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def listing_delete(request, pk):
    listing = editable_listing(request.user, pk, for_update=request.method == 'POST')
    if request.method == 'POST':
        listing.delete()
        messages.success(request, 'Food listing deleted successfully.')
        return redirect('listings:list')
    return render(request, 'listings/delete.html', {'listing': listing})


@never_cache
@login_required
@require_http_methods(['POST'])
@transaction.atomic
def listing_reserve(request, pk):
    if request.user.role != User.Role.RECIPIENT or not request.user.is_active:
        raise PermissionDenied

    listing = get_object_or_404(
        FoodListing.objects.select_for_update(of=('self',)).select_related('donor'), pk=pk)
    if listing.donor_id == request.user.pk:
        raise PermissionDenied

    now = timezone.now()
    if (
        listing.status != FoodListing.Status.AVAILABLE
        or listing.available_from > now
        or listing.expires_at <= now
        or not listing.donor.is_active
        or Reservation.objects.filter(listing=listing).exists()
    ):
        messages.error(request, 'This food listing is no longer available to reserve.')
        return redirect('listings:list')

    previous_status = listing.status
    Reservation.objects.create(listing=listing, recipient=request.user)
    listing.status = FoodListing.Status.RESERVED
    listing.save(update_fields=['status', 'updated_at'])
    ListingStatusHistory.objects.create(
        listing=listing,
        previous_status=previous_status,
        new_status=listing.status,
        changed_by=request.user,
    )
    messages.success(request, 'Food listing reserved. Coordinate pickup with the donor.')
    return redirect('listings:detail', pk=listing.pk)


@never_cache
@login_required
@require_http_methods(['POST'])
@transaction.atomic
def listing_confirm_collection(request, pk):
    if request.user.role != User.Role.DONOR or not request.user.is_active:
        raise PermissionDenied

    listing = get_object_or_404(
        FoodListing.objects.select_for_update(of=('self',)).filter(
            donor=request.user, status=FoodListing.Status.RESERVED),
        pk=pk,
    )
    reservation = get_object_or_404(
        Reservation.objects.select_for_update().filter(
            listing=listing, collected_at__isnull=True))

    previous_status = listing.status
    listing.status = FoodListing.Status.COMPLETED
    listing.save(update_fields=['status', 'updated_at'])
    reservation.collected_at = timezone.now()
    reservation.save(update_fields=['collected_at'])
    ListingStatusHistory.objects.create(
        listing=listing,
        previous_status=previous_status,
        new_status=listing.status,
        changed_by=request.user,
    )
    messages.success(request, 'Collection confirmed. The listing is now completed.')
    return redirect('listings:detail', pk=listing.pk)
