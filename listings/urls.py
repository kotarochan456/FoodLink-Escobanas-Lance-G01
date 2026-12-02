from django.urls import path
from . import views
app_name = 'listings'
urlpatterns = [
    path('', views.listing_list, name='list'),
    path('new/', views.listing_create, name='create'),
    path('<int:pk>/', views.listing_detail, name='detail'),
    path('<int:pk>/edit/', views.listing_update, name='update'),
    path('<int:pk>/delete/', views.listing_delete, name='delete'),
    path('<int:pk>/reserve/', views.listing_reserve, name='reserve'),
    path('<int:pk>/confirm-collection/', views.listing_confirm_collection, name='confirm_collection'),
]
