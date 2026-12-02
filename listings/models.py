from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class FoodListingQuerySet(models.QuerySet):
    def available(self):
        now = timezone.now()
        return self.filter(status='AVAILABLE', available_from__lte=now, expires_at__gt=now,
                           donor__is_active=True)


class FoodListing(models.Model):
    class Category(models.TextChoices):
        COOKED = 'COOKED', 'Cooked meals'
        PRODUCE = 'PRODUCE', 'Fruit and vegetables'
        BAKERY = 'BAKERY', 'Bread and bakery'
        PACKAGED = 'PACKAGED', 'Packaged food'
        OTHER = 'OTHER', 'Other'

    class Status(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        RESERVED = 'RESERVED', 'Reserved'
        COMPLETED = 'COMPLETED', 'Completed / no longer available'

    donor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                              related_name='food_listings')
    name = models.CharField(max_length=150)
    description = models.TextField(max_length=2000)
    category = models.CharField(max_length=12, choices=Category.choices)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], help_text='Number of portions or items available.')
    unit = models.CharField(max_length=40, help_text='For example: portions, bags, or cans.')
    pickup_location = models.CharField(max_length=200)
    available_from = models.DateTimeField('Available from')
    expires_at = models.DateTimeField('Best consumed before / expiry')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.AVAILABLE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    objects = FoodListingQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(category__in=['COOKED', 'PRODUCE', 'BAKERY', 'PACKAGED', 'OTHER']),
                name='listing_valid_category',
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='listing_quantity_positive'),
            models.CheckConstraint(condition=Q(expires_at__gt=F('available_from')), name='listing_dates_ordered'),
            models.CheckConstraint(condition=Q(status__in=['AVAILABLE', 'RESERVED', 'COMPLETED']), name='listing_valid_status'),
        ]
        indexes = [models.Index(fields=['status', 'expires_at'], name='listing_availability_idx')]

    def clean(self):
        super().clean()
        if self.available_from and self.expires_at and self.expires_at <= self.available_from:
            raise ValidationError({'expires_at': 'Expiry must be later than the availability time.'})

    @property
    def availability_label(self):
        if self.status == self.Status.COMPLETED:
            return 'Completed'
        if self.status == self.Status.RESERVED:
            return 'Reserved'
        if self.expires_at <= timezone.now():
            return 'Expired'
        if self.available_from > timezone.now():
            return 'Scheduled'
        return 'Available'

    def __str__(self):
        return self.name


class Reservation(models.Model):
    listing = models.OneToOneField(
        FoodListing, on_delete=models.PROTECT, related_name='reservation')
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='food_reservations')
    created_at = models.DateTimeField(auto_now_add=True)
    collected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'{self.listing} reserved by {self.recipient}'


class ListingStatusHistory(models.Model):
    listing = models.ForeignKey(
        FoodListing, on_delete=models.CASCADE, related_name='status_history')
    previous_status = models.CharField(
        max_length=12, choices=FoodListing.Status.choices, null=True, blank=True)
    new_status = models.CharField(max_length=12, choices=FoodListing.Status.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='listing_status_changes')
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['changed_at', 'pk']
        indexes = [models.Index(fields=['listing', 'changed_at'], name='listing_status_history_idx')]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(previous_status__isnull=True, new_status='AVAILABLE')
                    | Q(previous_status='AVAILABLE', new_status='RESERVED')
                    | Q(previous_status='RESERVED', new_status='COMPLETED')
                ),
                name='listing_status_history_valid_transition',
            ),
        ]

    def __str__(self):
        return f'{self.listing}: {self.previous_status or "New"} → {self.new_status}'
