from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    # ---------------- public ----------------
    path('', views.home, name='home'),
    path('contact/', views.contact, name='contact'),
    path('events/', views.upcoming_events, name='upcoming_events'),
    path('events/<int:pk>/', views.event_detail, name='event_detail'),

    # ---------------- fetch() / AJAX endpoints ----------------
    path('api/events/', views.api_events, name='api_events'),
    path('api/check-username/', views.api_check_username, name='api_check_username'),

    # ---------------- authentication ----------------
    path('login/', views.user_login, name='login'),
    path('signup/', views.signup, name='signup'),
    path('logout/', views.user_logout, name='logout'),

    path('password-reset/',
         auth_views.PasswordResetView.as_view(template_name='djangoapp/password_reset.html'),
         name='password_reset'),
    path('password-reset/done/',
         auth_views.PasswordResetDoneView.as_view(template_name='djangoapp/password_reset_done.html'),
         name='password_reset_done'),
    path('reset/<uidb64>/<token>/',
         auth_views.PasswordResetConfirmView.as_view(template_name='djangoapp/password_reset_confirm.html'),
         name='password_reset_confirm'),
    path('reset/done/',
         auth_views.PasswordResetCompleteView.as_view(template_name='djangoapp/password_reset_complete.html'),
         name='password_reset_complete'),

    # ---------------- student ----------------
    path('dashboard/', views.student_dashboard, name='dashboard'),
    path('events/<int:pk>/register/', views.register_event, name='register_event'),
    path('registrations/<int:reg_id>/pay/', views.payment, name='payment'),
    path('registrations/<int:reg_id>/resume/', views.resume_payment, name='resume_payment'),
    path('registrations/<int:reg_id>/cancel/', views.cancel_registration, name='cancel_registration'),
    path('receipt/<int:pk>/', views.receipt, name='receipt'),
    path('receipt/<int:pk>/csv/', views.receipt_csv, name='receipt_csv'),
    path('my-payments.csv', views.my_payments_csv, name='my_payments_csv'),
    path('profile-photo/update/', views.update_profile_photo, name='update_profile_photo'),
    path('profile-photo/<int:user_id>/', views.profile_photo, name='profile_photo'),
    path('photo/<int:pk>/', views.registration_photo, name='registration_photo'),

    # ---------------- admin (custom management panel) ----------------
    path('manage/', views.admin_dashboard, name='admin_dashboard'),

    path('manage/events/', views.EventListAdmin.as_view(), name='admin_events'),
    path('manage/events/calendar/', views.admin_calendar, name='admin_calendar'),
    path('manage/events/add/', views.EventCreateAdmin.as_view(), name='admin_event_add'),
    path('manage/events/<int:pk>/edit/', views.EventUpdateAdmin.as_view(), name='admin_event_edit'),
    path('manage/events/<int:pk>/delete/', views.EventDeleteAdmin.as_view(), name='admin_event_delete'),

    path('manage/categories/', views.CategoryListAdmin.as_view(), name='admin_categories'),
    path('manage/categories/<int:pk>/edit/', views.CategoryUpdateAdmin.as_view(), name='admin_category_edit'),
    path('manage/categories/<int:pk>/delete/', views.CategoryDeleteAdmin.as_view(), name='admin_category_delete'),

    path('manage/registrations/', views.admin_registrations, name='admin_registrations'),
    path('manage/registrations/export.csv', views.admin_registrations_csv, name='admin_registrations_csv'),
    path('manage/registrations/<int:pk>/edit/', views.RegistrationUpdateAdmin.as_view(), name='admin_registration_edit'),
    path('manage/registrations/<int:pk>/delete/', views.RegistrationDeleteAdmin.as_view(), name='admin_registration_delete'),

    path('manage/payments/', views.admin_payments, name='admin_payments'),
    path('manage/payments/export.csv', views.admin_payments_csv, name='admin_payments_csv'),
]
