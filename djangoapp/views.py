"""
Views of the College Event Management Portal.

Roles
-----
* Admin   (is_staff / is_superuser) – full CRUD on events, categories,
                                       registrations; sees payments; exports CSV.
* Student (normal user)             – browses events, registers, pays, downloads receipt.
                                       Students can NEVER create, edit or delete events.

Both function-based views (FBV) and class-based views (CBV) are used on purpose:
the student flow uses FBVs, the admin CRUD screens use generic CBVs.
"""

import calendar
import csv
import mimetypes
from datetime import date, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import (AdminRegistrationForm, CategoryForm, EventForm, PaymentForm,
                    ProfilePhotoForm, RegistrationForm, SignupForm)
from .models import Category, Event, Payment, Profile, Registration


# ==================================================================
# ROLE HELPERS  (Role-Based Access Control)
# ==================================================================
def is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def admin_required(view):
    """Only admins. Not logged in -> login page.  Logged in student -> 403."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def student_required(view):
    """Only students (admins manage events, they do not register for them)."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if is_admin(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


class AdminRequiredMixin(LoginRequiredMixin):
    """Same rule for class-based views."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not is_admin(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


PER_PAGE = 10
DASHBOARD_PER_PAGE = 5


def paginate(request, queryset, per_page=PER_PAGE):
    """Returns (page_obj, querystring_without_page) for the pagination bar."""
    page_obj = Paginator(queryset, per_page).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    return page_obj, params.urlencode()


# ==================================================================
# CSV HELPERS
# ==================================================================
def safe_cell(value):
    """Stop spreadsheet formula injection (=cmd|..., +, -, @)."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@') else text


def csv_response(filename, header, rows):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('﻿')   # BOM so Excel opens UTF-8 (₹) correctly
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(c) for c in row])
    return response


RECEIPT_HEADER = [
    'Receipt No', 'Transaction ID', 'Paid On', 'Participant', 'Email', 'Phone',
    'Event', 'Category', 'Event Date', 'Start Time', 'Venue',
    'Amount (INR)', 'Payment Method', 'Payment Detail', 'Payment Status',
]


def receipt_row(p):
    r, e = p.registration, p.registration.event
    return [
        p.receipt_no, p.transaction_id, timezone.localtime(p.paid_at).strftime('%d-%m-%Y %H:%M'),
        r.name, r.email, r.phone, e.title, e.category.name,
        e.event_date.strftime('%d-%m-%Y'), e.start_time.strftime('%I:%M %p'), e.venue,
        p.amount, p.get_method_display(), p.reference, p.get_status_display(),
    ]


# ==================================================================
# PUBLIC PAGES
# ==================================================================
def home(request):
    today = timezone.localdate()
    upcoming = Event.objects.filter(event_date__gte=today).select_related('category')
    context = {
        'next_event': upcoming.first(),
        'featured': upcoming[:3],
        'categories': Category.objects.annotate(n=Count('events', filter=Q(events__event_date__gte=today))),
        'stats': {
            'events': upcoming.count(),
            'students': Registration.objects.exclude(status=Registration.CANCELLED).values('user').distinct().count(),
            'categories': Category.objects.count(),
        },
    }
    return render(request, 'djangoapp/home.html', context)


def contact(request):
    return render(request, 'djangoapp/contact.html')


def filter_events(params):
    """Shared by the events page and the fetch() JSON endpoint (search + conditions)."""
    today = timezone.localdate()
    events = Event.objects.select_related('category').annotate(
        taken=Count('registrations', filter=~Q(registrations__status=Registration.CANCELLED))
    )
    q = (params.get('q') or '').strip()
    if q:
        events = events.filter(Q(title__icontains=q) | Q(venue__icontains=q) | Q(description__icontains=q))
    category = params.get('category')
    if category and category.isdigit():
        events = events.filter(category_id=int(category))
    fee = params.get('fee')
    if fee == 'free':
        events = events.filter(fee=0)
    elif fee == 'paid':
        events = events.filter(fee__gt=0)
    if params.get('show') != 'all':
        events = events.filter(event_date__gte=today)
    for key, lookup in (('from', 'event_date__gte'), ('to', 'event_date__lte')):
        raw = params.get(key)
        if raw:
            try:
                events = events.filter(**{lookup: date.fromisoformat(raw)})
            except ValueError:
                pass
    return events.order_by('event_date', 'start_time')


def group_by_date(events):
    groups = {}
    for ev in events:
        groups.setdefault(ev.event_date, []).append(ev)
    return [{'date': d, 'events': evs} for d, evs in groups.items()]


def upcoming_events(request):
    params = request.GET.copy()
    remembered = None
    # COOKIE: the last category the visitor filtered on is remembered for 30 days
    if not any(k in params for k in ('q', 'category', 'fee', 'show', 'from', 'to', 'all')):
        remembered = request.COOKIES.get('last_category')
        if remembered and remembered.isdigit() and Category.objects.filter(pk=remembered).exists():
            params['category'] = remembered
        else:
            remembered = None

    events = filter_events(params)
    ctx = {
        'groups': group_by_date(events),
        'count': events.count(),
        'categories': Category.objects.all(),
        'f': params,
        'remembered': remembered,
    }
    # SESSION: recently viewed events
    recent_ids = request.session.get('recent_events', [])
    ctx['recent'] = [e for i in recent_ids if (e := Event.objects.filter(pk=i).first())]
    if request.user.is_authenticated:
        ctx['my_event_ids'] = set(request.user.registrations.exclude(status=Registration.CANCELLED).values_list('event_id', flat=True))
    response = render(request, 'djangoapp/upcoming_events.html', ctx)
    if 'category' in request.GET:
        if request.GET['category']:
            response.set_cookie('last_category', request.GET['category'], max_age=60 * 60 * 24 * 30, samesite='Lax')
        else:
            response.delete_cookie('last_category')
    return response


@require_GET
def api_events(request):
    """fetch() endpoint: returns the filtered event cards as ready-made HTML."""
    events = filter_events(request.GET)
    ctx = {'groups': group_by_date(events), 'f': request.GET}
    if request.user.is_authenticated:
        ctx['my_event_ids'] = set(request.user.registrations.exclude(status=Registration.CANCELLED).values_list('event_id', flat=True))
    html = render_to_string('djangoapp/_event_groups.html', ctx, request=request)
    return JsonResponse({'count': events.count(), 'html': html})


def event_detail(request, pk):
    event = get_object_or_404(Event.objects.select_related('category'), pk=pk)
    # SESSION: remember the last 4 viewed events
    recent = [i for i in request.session.get('recent_events', []) if i != event.pk]
    request.session['recent_events'] = ([event.pk] + recent)[:4]

    registration = None
    if request.user.is_authenticated and not is_admin(request.user):
        registration = Registration.objects.filter(user=request.user, event=event).first()
    return render(request, 'djangoapp/event_detail.html', {'event': event, 'registration': registration})


# ==================================================================
# AUTHENTICATION
# ==================================================================
def signup(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = SignupForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Account created! Please log in.')
        return redirect('login')
    return render(request, 'djangoapp/signup.html', {'form': form})


def user_login(request):
    if request.user.is_authenticated:
        return redirect('admin_dashboard' if is_admin(request.user) else 'dashboard')
    form = AuthenticationForm(request, data=request.POST or None)
    for f in form.fields.values():
        f.widget.attrs['class'] = 'form-control'
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        # SESSION: "remember me" decides how long the session lives
        if request.POST.get('remember'):
            request.session.set_expiry(60 * 60 * 24 * 14)
        else:
            request.session.set_expiry(0)          # until the browser is closed
        nxt = request.POST.get('next') or request.GET.get('next')
        if nxt and nxt.startswith('/') and not nxt.startswith('//'):
            return redirect(nxt)
        return redirect('admin_dashboard' if is_admin(user) else 'dashboard')
    return render(request, 'djangoapp/login.html', {'form': form, 'next': request.GET.get('next', '')})


@require_POST
def user_logout(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('login')


@require_GET
def api_check_username(request):
    """fetch() endpoint used on the sign-up page."""
    username = (request.GET.get('username') or '').strip()
    if len(username) < 3:
        return JsonResponse({'available': False, 'message': 'Username must be at least 3 characters.'})
    taken = User.objects.filter(username__iexact=username).exists()
    return JsonResponse({
        'available': not taken,
        'message': 'That username is already taken.' if taken else 'Username is available.',
    })


# ==================================================================
# STUDENT: REGISTRATION → PAYMENT → RECEIPT
# ==================================================================
@student_required
def student_dashboard(request):
    regs = (Registration.objects.filter(user=request.user)
            .select_related('event', 'event__category', 'payment').order_by('event__event_date'))
    latest = regs.exclude(status=Registration.CANCELLED).order_by('-registered_at').first()
    paid = Payment.objects.filter(registration__user=request.user, status=Payment.PAID)
    context = {
        'registrations': regs,
        'avatar': latest,
        'has_profile_photo': Profile.objects.filter(user=request.user).exists(),
        'display_name': request.user.get_full_name() or request.user.username,
        'total_paid': paid.aggregate(t=Sum('amount'))['t'] or 0,
        'confirmed_count': regs.filter(status=Registration.CONFIRMED).count(),
        'pending_count': regs.filter(status=Registration.PENDING).count(),
    }
    recent_ids = request.session.get('recent_events', [])
    context['recent'] = [e for i in recent_ids if (e := Event.objects.filter(pk=i).first())]
    return render(request, 'djangoapp/user_dashboard.html', context)


@student_required
def register_event(request, pk):
    event = get_object_or_404(Event.objects.select_related('category'), pk=pk)
    existing = Registration.objects.filter(user=request.user, event=event).first()

    if existing and existing.status == Registration.CONFIRMED:
        messages.info(request, 'You are already registered for this event.')
        return redirect('dashboard')
    if existing and existing.status == Registration.PENDING:
        messages.info(request, 'You already have a registration waiting for payment.')
        return redirect('resume_payment', reg_id=existing.pk)
    if not event.registration_open:
        messages.error(request, f'Registration is not available for this event ({event.closed_reason}).')
        return redirect('event_detail', pk=event.pk)

    # existing is None or a CANCELLED row that we re-use (unique user+event constraint)
    form = RegistrationForm(request.POST or None, request.FILES or None, instance=existing, user=request.user)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=event.pk)
            if event.seats_left <= 0:
                messages.error(request, 'Sorry, the last seat was just taken.')
                return redirect('event_detail', pk=event.pk)
            reg = form.save(commit=False)
            reg.user, reg.event = request.user, event
            reg.name = request.user.get_full_name() or request.user.username   # fetched from account
            reg.status = Registration.PENDING
            reg.save()

            if event.is_free:
                Payment.objects.create(
                    registration=reg, amount=0, method=Payment.FREE,
                    transaction_id=Payment.new_transaction_id(), status=Payment.PAID,
                )
                reg.status = Registration.CONFIRMED
                reg.save(update_fields=['status'])
                messages.success(request, 'Registration confirmed! This event is free.')
                return redirect('receipt', pk=reg.payment.pk)

        request.session['checkout_reg'] = reg.pk          # SESSION: carry the registration to payment
        messages.success(request, 'Details saved. Complete the payment to confirm your seat.')
        return redirect('payment', reg_id=reg.pk)

    return render(request, 'djangoapp/register_event.html', {'form': form, 'event': event})


@student_required
def resume_payment(request, reg_id):
    reg = get_object_or_404(Registration, pk=reg_id, user=request.user, status=Registration.PENDING)
    request.session['checkout_reg'] = reg.pk
    return redirect('payment', reg_id=reg.pk)


@student_required
def payment(request, reg_id):
    reg = get_object_or_404(Registration.objects.select_related('event', 'event__category'), pk=reg_id, user=request.user)
    if reg.status == Registration.CONFIRMED:
        return redirect('receipt', pk=reg.payment.pk)
    if reg.status == Registration.CANCELLED:
        raise Http404
    if request.session.get('checkout_reg') != reg.pk:
        return redirect('resume_payment', reg_id=reg.pk)

    form = PaymentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            pay = Payment.objects.create(
                registration=reg,
                amount=reg.event.fee,
                method=form.cleaned_data['method'],
                reference=form.cleaned_data.get('reference', ''),
                transaction_id=Payment.new_transaction_id(),
                status=Payment.PAID,
            )
            reg.status = Registration.CONFIRMED
            reg.save(update_fields=['status'])
        request.session.pop('checkout_reg', None)
        try:
            send_mail(
                f'Payment received – {reg.event.title}',
                f'Hi {reg.name},\n\nYour payment of Rs. {pay.amount} for {reg.event.title} on '
                f'{reg.event.event_date:%d %b %Y} was successful.\nReceipt: {pay.receipt_no}\n'
                f'Transaction: {pay.transaction_id}\n\nSee you there!',
                None, [reg.email], fail_silently=True,
            )
        except Exception:
            pass
        messages.success(request, 'Payment successful! Your registration is confirmed.')
        return redirect('receipt', pk=pay.pk)
    return render(request, 'djangoapp/payment.html', {'form': form, 'reg': reg, 'event': reg.event})


@student_required
@require_POST
def cancel_registration(request, reg_id):
    reg = get_object_or_404(Registration, pk=reg_id, user=request.user)
    if reg.status != Registration.PENDING:
        messages.error(request, 'Only registrations that are waiting for payment can be cancelled.')
    else:
        reg.status = Registration.CANCELLED
        reg.save(update_fields=['status'])
        request.session.pop('checkout_reg', None)
        messages.info(request, 'Registration cancelled.')
    return redirect('dashboard')


@login_required
def receipt(request, pk):
    pay = get_object_or_404(
        Payment.objects.select_related('registration__event__category', 'registration__user'), pk=pk)
    if pay.registration.user_id != request.user.id and not is_admin(request.user):
        raise PermissionDenied
    return render(request, 'djangoapp/receipt.html', {'pay': pay, 'reg': pay.registration, 'event': pay.registration.event})


@login_required
def receipt_csv(request, pk):
    pay = get_object_or_404(
        Payment.objects.select_related('registration__event__category', 'registration__user'), pk=pk)
    if pay.registration.user_id != request.user.id and not is_admin(request.user):
        raise PermissionDenied
    return csv_response(f'{pay.receipt_no}.csv', RECEIPT_HEADER, [receipt_row(pay)])


@student_required
def my_payments_csv(request):
    pays = Payment.objects.filter(registration__user=request.user).select_related('registration__event__category')
    return csv_response('my_payments.csv', RECEIPT_HEADER, [receipt_row(p) for p in pays])


@student_required
@require_POST
def update_profile_photo(request):
    """Lets a student add / replace the dashboard photo (older accounts had none)."""
    form = ProfilePhotoForm(request.POST, request.FILES)
    if form.is_valid():
        profile = Profile.objects.filter(user=request.user).first()
        if profile:
            profile.photo.delete(save=False)          # remove the old file from disk
            profile.photo = form.cleaned_data['photo']
            profile.save()
        else:
            Profile.objects.create(user=request.user, photo=form.cleaned_data['photo'])
        messages.success(request, 'Profile photo updated.')
    else:
        messages.error(request, ' '.join(form.errors.get('photo', ['Please choose a valid photo.'])))
    return redirect('dashboard')


@login_required
def profile_photo(request, user_id):
    """Sign-up photo: visible to its owner and to admins only."""
    profile = get_object_or_404(Profile, user_id=user_id)
    if profile.user_id != request.user.id and not is_admin(request.user):
        raise PermissionDenied
    ctype = mimetypes.guess_type(profile.photo.name)[0] or 'application/octet-stream'
    return FileResponse(profile.photo.open('rb'), content_type=ctype)


@login_required
def registration_photo(request, pk):
    """Photos are personal data: only the owner and admins may see them."""
    reg = get_object_or_404(Registration, pk=pk)
    if reg.user_id != request.user.id and not is_admin(request.user):
        raise PermissionDenied
    if not reg.photo:
        raise Http404
    ctype = mimetypes.guess_type(reg.photo.name)[0] or 'application/octet-stream'
    return FileResponse(reg.photo.open('rb'), content_type=ctype)


# ==================================================================
# ADMIN: DASHBOARD
# ==================================================================
@admin_required
def admin_dashboard(request):
    today = timezone.localdate()
    events = Event.objects.all()
    revenue = Payment.objects.filter(status=Payment.PAID).aggregate(t=Sum('amount'))['t'] or 0
    context = {
        'n_events': events.count(),
        'n_upcoming': events.filter(event_date__gte=today).count(),
        'n_regs': Registration.objects.exclude(status=Registration.CANCELLED).count(),
        'n_pending': Registration.objects.filter(status=Registration.PENDING).count(),
        'revenue': revenue,
        # each dashboard table has its own page parameter so they paginate independently
        'upcoming': Paginator(
            events.filter(event_date__gte=today).select_related('category').annotate(
                taken=Count('registrations', filter=~Q(registrations__status=Registration.CANCELLED))
            ).order_by('event_date', 'start_time'),
            DASHBOARD_PER_PAGE).get_page(request.GET.get('ev_page')),
        'recent_regs': Paginator(
            Registration.objects.select_related('event', 'user').order_by('-registered_at'),
            DASHBOARD_PER_PAGE).get_page(request.GET.get('reg_page')),
        'by_category': Category.objects.annotate(
            n=Count('events__registrations', filter=~Q(events__registrations__status=Registration.CANCELLED))),
    }
    return render(request, 'djangoapp/admin_dashboard.html', context)


# ==================================================================
# ADMIN: EVENTS  (class-based CRUD)
# ==================================================================
class EventListAdmin(AdminRequiredMixin, ListView):
    template_name = 'djangoapp/admin_events.html'
    context_object_name = 'events'
    paginate_by = PER_PAGE

    def paginate_queryset(self, queryset, page_size):
        # an out-of-range ?page= shows the last page instead of a 404
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get('page'))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_queryset(self):
        p = self.request.GET
        qs = filter_events({**p.dict(), 'show': p.get('show', 'all')})
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['groups'] = group_by_date(ctx['events'])      # events of the current page only
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx['qs'] = params.urlencode()
        ctx['categories'] = Category.objects.all()
        ctx['f'] = self.request.GET
        ctx['today'] = timezone.localdate()
        return ctx


class EventCreateAdmin(AdminRequiredMixin, CreateView):
    model = Event
    form_class = EventForm
    template_name = 'djangoapp/admin_event_form.html'
    success_url = reverse_lazy('admin_events')

    def get_initial(self):
        initial = super().get_initial()
        raw = self.request.GET.get('date')       # "+" button in the calendar pre-fills the date
        if raw:
            try:
                d = date.fromisoformat(raw)
                initial['event_date'] = d
                initial['registration_deadline'] = d - timedelta(days=1)
            except ValueError:
                pass
        return initial

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        messages.success(self.request, f'Event "{form.instance.title}" created.')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['heading'] = 'Add New Event'
        return ctx


class EventUpdateAdmin(AdminRequiredMixin, UpdateView):
    model = Event
    form_class = EventForm
    template_name = 'djangoapp/admin_event_form.html'
    success_url = reverse_lazy('admin_events')

    def form_valid(self, form):
        messages.success(self.request, f'Event "{form.instance.title}" updated.')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['heading'] = 'Edit Event'
        return ctx


class EventDeleteAdmin(AdminRequiredMixin, DeleteView):
    model = Event
    template_name = 'djangoapp/admin_confirm_delete.html'
    success_url = reverse_lazy('admin_events')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        n = self.object.registrations.count()
        ctx.update({
            'what': 'event', 'title': self.object.title, 'back': reverse('admin_events'),
            'warning': (f'{n} registration(s) and their payment records will be deleted with this event.'
                        if n else 'No one has registered for this event yet.'),
        })
        return ctx

    def form_valid(self, form):
        messages.success(self.request, f'Event "{self.object.title}" deleted.')
        return super().form_valid(form)


@admin_required
def admin_calendar(request):
    """Month calendar: every date shows its events and a "+" to add one on that date."""
    today = timezone.localdate()
    try:
        year, month = (int(x) for x in request.GET.get('month', f'{today:%Y-%m}').split('-'))
        first = date(year, month, 1)
    except (ValueError, TypeError):
        first = today.replace(day=1)
    last_day = calendar.monthrange(first.year, first.month)[1]
    events = Event.objects.filter(event_date__range=(first, first.replace(day=last_day))).select_related('category')
    by_day = {}
    for ev in events:
        by_day.setdefault(ev.event_date, []).append(ev)

    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month):
        weeks.append([{'date': d, 'in_month': d.month == first.month, 'is_today': d == today,
                       'events': by_day.get(d, [])} for d in week])
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = (first.replace(day=last_day) + timedelta(days=1))
    return render(request, 'djangoapp/admin_calendar.html', {
        'weeks': weeks, 'month_label': first.strftime('%B %Y'),
        'prev': prev_m.strftime('%Y-%m'), 'next': next_m.strftime('%Y-%m'),
        'weekdays': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
        'event_count': events.count(),
    })


# ==================================================================
# ADMIN: CATEGORIES
# ==================================================================
class CategoryListAdmin(AdminRequiredMixin, ListView):
    template_name = 'djangoapp/admin_categories.html'
    context_object_name = 'categories'

    def get_queryset(self):
        return Category.objects.annotate(n=Count('events'))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['form'] = CategoryForm()
        return ctx

    def post(self, request, *args, **kwargs):          # quick "add category" form on the same page
        form = CategoryForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Category added.')
            return redirect('admin_categories')
        self.object_list = self.get_queryset()
        ctx = self.get_context_data()
        ctx['form'] = form
        return self.render_to_response(ctx)


class CategoryUpdateAdmin(AdminRequiredMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'djangoapp/admin_event_form.html'
    success_url = reverse_lazy('admin_categories')

    def form_valid(self, form):
        messages.success(self.request, 'Category updated.')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['heading'] = 'Edit Category'
        ctx['cancel_url'] = reverse('admin_categories')
        return ctx


class CategoryDeleteAdmin(AdminRequiredMixin, DeleteView):
    model = Category
    template_name = 'djangoapp/admin_confirm_delete.html'
    success_url = reverse_lazy('admin_categories')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        n = self.object.events.count()
        ctx.update({'what': 'category', 'title': self.object.name, 'back': reverse('admin_categories'),
                    'warning': (f'This category still has {n} event(s) and cannot be deleted until they are moved or removed.'
                                if n else 'This category has no events.'), 'blocked': n > 0})
        return ctx

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, 'Category is in use and cannot be deleted.')
            return redirect('admin_categories')
        messages.success(self.request, 'Category deleted.')
        return response


# ==================================================================
# ADMIN: REGISTRATIONS & PAYMENTS
# ==================================================================
def filter_registrations(params):
    qs = Registration.objects.select_related('event', 'event__category', 'user').prefetch_related('payment')
    q = (params.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(user__username__icontains=q))
    if (params.get('event') or '').isdigit():
        qs = qs.filter(event_id=int(params['event']))
    if (params.get('category') or '').isdigit():
        qs = qs.filter(event__category_id=int(params['category']))
    if params.get('status') == 'active':          # everything except cancelled
        qs = qs.exclude(status=Registration.CANCELLED)
    elif params.get('status') in dict(Registration.STATUS_CHOICES):
        qs = qs.filter(status=params['status'])
    return qs.order_by('-registered_at')


@admin_required
def admin_registrations(request):
    page_obj, qs = paginate(request, filter_registrations(request.GET))
    return render(request, 'djangoapp/admin_registrations.html', {
        'registrations': page_obj, 'page_obj': page_obj, 'qs': qs,
        'events': Event.objects.all(),
        'categories': Category.objects.all(),
        'statuses': Registration.STATUS_CHOICES,
        'f': request.GET,
    })


@admin_required
def admin_registrations_csv(request):
    regs = filter_registrations(request.GET)
    rows = []
    for r in regs:
        pay = getattr(r, 'payment', None)
        rows.append([
            r.pk, r.name, r.user.username, r.email, r.phone, r.get_department_display(), r.gender,
            r.event.title, r.event.category.name, r.event.event_date.strftime('%d-%m-%Y'),
            r.get_status_display(), pay.receipt_no if pay else '', pay.amount if pay else '',
            timezone.localtime(r.registered_at).strftime('%d-%m-%Y %H:%M'),
        ])
    return csv_response('registrations.csv', [
        'ID', 'Name', 'Username', 'Email', 'Phone', 'Department', 'Gender', 'Event', 'Category',
        'Event Date', 'Status', 'Receipt No', 'Amount (INR)', 'Registered At'], rows)


class RegistrationUpdateAdmin(AdminRequiredMixin, UpdateView):
    model = Registration
    form_class = AdminRegistrationForm
    template_name = 'djangoapp/admin_event_form.html'
    success_url = reverse_lazy('admin_registrations')

    def form_valid(self, form):
        reg = form.save()
        pay = getattr(reg, 'payment', None)
        if reg.status == Registration.CANCELLED and pay and pay.status == Payment.PAID and pay.amount > 0:
            pay.status = Payment.REFUNDED         # cancelled by admin → payment marked refunded
            pay.save(update_fields=['status'])
        messages.success(self.request, 'Registration updated.')
        return redirect(self.success_url)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['heading'] = 'Edit Registration'
        ctx['cancel_url'] = reverse('admin_registrations')
        return ctx


class RegistrationDeleteAdmin(AdminRequiredMixin, DeleteView):
    model = Registration
    template_name = 'djangoapp/admin_confirm_delete.html'
    success_url = reverse_lazy('admin_registrations')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update({'what': 'registration', 'title': f'{self.object.name} – {self.object.event.title}',
                    'back': reverse('admin_registrations'),
                    'warning': 'The linked payment record (if any) will be deleted as well.'})
        return ctx

    def form_valid(self, form):
        messages.success(self.request, 'Registration deleted.')
        return super().form_valid(form)


@admin_required
def admin_payments(request):
    pays = Payment.objects.select_related('registration__event', 'registration__user').order_by('-paid_at')
    total = pays.filter(status=Payment.PAID).aggregate(t=Sum('amount'))['t'] or 0
    page_obj, qs = paginate(request, pays)
    return render(request, 'djangoapp/admin_payments.html', {'payments': page_obj, 'page_obj': page_obj, 'qs': qs, 'total': total})


@admin_required
def admin_payments_csv(request):
    pays = Payment.objects.select_related('registration__event__category')
    return csv_response('all_payments.csv', RECEIPT_HEADER, [receipt_row(p) for p in pays])
