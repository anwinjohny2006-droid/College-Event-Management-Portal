"""Customised Django admin (the built-in /django-admin/ site)."""

import csv

from django.contrib import admin
from django.http import HttpResponse
from django.utils.html import format_html

from .models import Category, Event, Payment, Profile, Registration


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'icon', 'description')
    search_fields = ('name',)


class RegistrationInline(admin.TabularInline):
    model = Registration
    extra = 0
    fields = ('name', 'email', 'phone', 'status')
    readonly_fields = ('name', 'email', 'phone')
    can_delete = False
    show_change_link = True


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'event_date', 'start_time', 'venue', 'fee', 'capacity', 'seats_left')
    list_filter = ('category', 'event_date')
    search_fields = ('title', 'venue')
    date_hierarchy = 'event_date'
    ordering = ('event_date',)
    inlines = [RegistrationInline]

    @admin.display(description='Seats left')
    def seats_left(self, obj):
        return obj.seats_left

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.action(description='Export selected registrations to CSV')
def export_csv(modeladmin, request, queryset):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="registrations.csv"'
    writer = csv.writer(response)
    writer.writerow(['ID', 'Name', 'Email', 'Phone', 'Event', 'Status'])
    for r in queryset.select_related('event'):
        writer.writerow([r.id, r.name, r.email, r.phone, r.event.title, r.get_status_display()])
    return response


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ('id', 'thumb', 'name', 'event', 'phone', 'department', 'status', 'registered_at')
    list_filter = ('status', 'event__category', 'department', 'gender')
    search_fields = ('name', 'email', 'phone', 'event__title')
    list_select_related = ('event',)
    actions = [export_csv]
    ordering = ('-registered_at',)

    @admin.display(description='Photo')
    def thumb(self, obj):
        if obj.photo:
            return format_html('<a href="{}" target="_blank">View</a>', f'/photo/{obj.pk}/')
        return '—'


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('receipt_no', 'registration', 'amount', 'method', 'status', 'transaction_id', 'paid_at')
    list_filter = ('method', 'status')
    search_fields = ('transaction_id', 'registration__name')
    date_hierarchy = 'paid_at'


admin.site.site_header = 'College Event Management – Administration'
admin.site.site_title = 'College Events'
admin.site.index_title = 'Database management'


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'photo')
    search_fields = ('user__username',)
