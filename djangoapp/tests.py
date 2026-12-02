import csv
import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Category, Event, Payment, Profile, Registration

# smallest valid PNG
PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde'
       b'\x00\x00\x00\x0cIDAT\x08\xd7c\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xdc\xccY\xe7\x00\x00\x00\x00IEND\xaeB`\x82')


@override_settings(MEDIA_ROOT='/tmp/college_events_test_media')
class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('boss', 'boss@x.com', 'pass12345', is_staff=True, is_superuser=True)
        self.student = User.objects.create_user('stu', 'stu@x.com', 'pass12345')
        self.other = User.objects.create_user('other', 'o@x.com', 'pass12345')
        self.cat = Category.objects.create(name='Gaming')
        self.today = timezone.localdate()
        self.event = self.make_event('Mini Militia', fee=100, days=5)

    def make_event(self, title, fee=100, days=5, capacity=2):
        d = self.today + timedelta(days=days)
        return Event.objects.create(title=title, category=self.cat, venue='Room 1', event_date=d,
                                    start_time='09:00', registration_deadline=d - timedelta(days=1),
                                    fee=Decimal(fee), capacity=capacity)

    def reg_data(self, **kw):
        data = {'name': 'ignored', 'email': 'stu@x.com', 'phone': '9876543210', 'department': 'DS', 'gender': 'Male',
                'photo': SimpleUploadedFile('me.png', PNG, content_type='image/png')}
        data.update(kw)
        return data

    def pay_data(self, **kw):
        data = {'method': 'UPI', 'upi_id': 'stu@okbank'}
        data.update(kw)
        return data


class AccessControlTests(Base):
    def test_student_cannot_manage_events(self):
        self.client.login(username='stu', password='pass12345')
        for url in (reverse('admin_dashboard'), reverse('admin_events'), reverse('admin_event_add'),
                    reverse('admin_event_edit', args=[self.event.pk]), reverse('admin_event_delete', args=[self.event.pk]),
                    reverse('admin_registrations'), reverse('admin_payments')):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        # and cannot POST create/delete either
        r = self.client.post(reverse('admin_event_delete', args=[self.event.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        r = self.client.post(reverse('admin_event_add'), {'title': 'Hack'})
        self.assertEqual(r.status_code, 403)

    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse('admin_events'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])

    def test_admin_cannot_register_for_events(self):
        self.client.login(username='boss', password='pass12345')
        self.assertEqual(self.client.get(reverse('register_event', args=[self.event.pk])).status_code, 403)

    def test_login_redirects_by_role(self):
        r = self.client.post(reverse('login'), {'username': 'boss', 'password': 'pass12345'})
        self.assertRedirects(r, reverse('admin_dashboard'))
        self.client.logout()
        r = self.client.post(reverse('login'), {'username': 'stu', 'password': 'pass12345'})
        self.assertRedirects(r, reverse('dashboard'))


class AdminEventCrudTests(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='boss', password='pass12345')

    def form(self, **kw):
        d = self.today + timedelta(days=30)
        data = {'title': 'Chess', 'category': self.cat.pk, 'event_date': d, 'start_time': '10:00', 'venue': 'Hall',
                'registration_deadline': d - timedelta(days=2), 'fee': '50', 'capacity': 10, 'description': ''}
        data.update(kw)
        return data

    def test_create_read_update_delete(self):
        r = self.client.post(reverse('admin_event_add'), self.form())
        self.assertRedirects(r, reverse('admin_events'))
        ev = Event.objects.get(title='Chess')
        self.assertEqual(ev.created_by, self.admin)
        self.assertContains(self.client.get(reverse('admin_events')), 'Chess')

        r = self.client.post(reverse('admin_event_edit', args=[ev.pk]), self.form(title='Chess Open', fee='75'))
        self.assertRedirects(r, reverse('admin_events'))
        ev.refresh_from_db()
        self.assertEqual((ev.title, ev.fee), ('Chess Open', Decimal('75')))

        r = self.client.post(reverse('admin_event_delete', args=[ev.pk]))
        self.assertRedirects(r, reverse('admin_events'))
        self.assertFalse(Event.objects.filter(pk=ev.pk).exists())

    def test_duplicate_event_same_date_rejected(self):
        self.client.post(reverse('admin_event_add'), self.form())
        r = self.client.post(reverse('admin_event_add'), self.form())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already exists on that date')
        self.assertEqual(Event.objects.filter(title='Chess').count(), 1)

    def test_same_title_other_date_allowed(self):
        self.client.post(reverse('admin_event_add'), self.form())
        d = self.today + timedelta(days=31)
        r = self.client.post(reverse('admin_event_add'), self.form(event_date=d, registration_deadline=d))
        self.assertRedirects(r, reverse('admin_events'))

    def test_invalid_values_rejected(self):
        d = self.today + timedelta(days=30)
        r = self.client.post(reverse('admin_event_add'), self.form(registration_deadline=d + timedelta(days=1)))
        self.assertContains(r, 'Deadline cannot be after')
        r = self.client.post(reverse('admin_event_add'), self.form(fee='-5', title='X1'))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse('admin_event_add'), self.form(capacity=0, title='X2'))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse('admin_event_add'), self.form(event_date=self.today - timedelta(days=1),
                                                                    registration_deadline=self.today - timedelta(days=2), title='X3'))
        self.assertContains(r, 'cannot be scheduled in the past')

    def test_database_level_constraints(self):
        d = self.today + timedelta(days=3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(title='Bad', category=self.cat, venue='v', event_date=d, start_time='09:00',
                                 registration_deadline=d + timedelta(days=1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(title='Bad2', category=self.cat, venue='v', event_date=d, start_time='09:00',
                                 registration_deadline=d, fee=Decimal('-1'))

    def test_calendar_and_prefill_date(self):
        r = self.client.get(reverse('admin_calendar'))
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse('admin_event_add') + '?date=2030-05-17')
        self.assertContains(r, '2030-05-17')

    def test_category_in_use_cannot_be_deleted(self):
        r = self.client.post(reverse('admin_category_delete', args=[self.cat.pk]))
        self.assertRedirects(r, reverse('admin_categories'))
        self.assertTrue(Category.objects.filter(pk=self.cat.pk).exists())


class StudentFlowTests(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='stu', password='pass12345')

    def test_name_prefilled_from_username_and_cannot_be_changed(self):
        r = self.client.get(reverse('register_event', args=[self.event.pk]))
        self.assertContains(r, 'value="stu"')
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data(name='Hacker'))
        self.assertEqual(Registration.objects.get().name, 'stu')

    def test_full_paid_flow_and_csv_receipt(self):
        r = self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg = Registration.objects.get()
        self.assertRedirects(r, reverse('payment', args=[reg.pk]))
        self.assertEqual(reg.status, Registration.PENDING)

        r = self.client.post(reverse('payment', args=[reg.pk]), self.pay_data())
        pay = Payment.objects.get()
        self.assertRedirects(r, reverse('receipt', args=[pay.pk]))
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.CONFIRMED)
        self.assertEqual(pay.amount, Decimal('100.00'))

        r = self.client.get(reverse('receipt', args=[pay.pk]))
        self.assertContains(r, pay.transaction_id)
        r = self.client.get(reverse('receipt_csv', args=[pay.pk]))
        self.assertEqual(r['Content-Type'].split(';')[0], 'text/csv')
        rows = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 2)
        self.assertIn('Receipt No', rows[0])
        self.assertEqual(rows[1][3], 'stu')

        # dashboard shows the uploaded photo
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, reverse('registration_photo', args=[reg.pk]))
        self.assertEqual(self.client.get(reverse('registration_photo', args=[reg.pk])).status_code, 200)

    def test_duplicate_registration_blocked(self):
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        self.assertEqual(Registration.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Registration.objects.create(user=self.student, event=self.event, name='a', email='a@a.com',
                                        phone='1234567890', department='DS', gender='Male', photo='x.png')

    def test_validation_errors(self):
        url = reverse('register_event', args=[self.event.pk])
        r = self.client.post(url, self.reg_data(phone='12345'))
        self.assertContains(r, 'exactly 10 digits')
        r = self.client.post(url, self.reg_data(photo=SimpleUploadedFile('a.exe', b'MZ', content_type='image/png')))
        self.assertContains(r, 'Only JPG, JPEG, PNG and WEBP')
        r = self.client.post(url, self.reg_data(photo=SimpleUploadedFile('a.png', b'not an image at all', content_type='image/png')))
        self.assertContains(r, 'not a valid image')
        r = self.client.post(url, self.reg_data(photo=SimpleUploadedFile('a.png', PNG + b'0' * (2 * 1024 * 1024), content_type='image/png')))
        self.assertContains(r, 'exceed 2 MB')
        self.assertEqual(Registration.objects.count(), 0)

    def test_payment_validation(self):
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg = Registration.objects.get()
        url = reverse('payment', args=[reg.pk])
        self.assertContains(self.client.post(url, self.pay_data(upi_id='nonsense')), 'valid UPI')
        bad_card = {'method': 'CARD', 'card_number': '4242 4242 4242 4241', 'card_name': 'A', 'expiry': '12/40', 'cvv': '123'}
        self.assertContains(self.client.post(url, bad_card), 'valid 16-digit')
        expired = dict(bad_card, card_number='4242 4242 4242 4242', expiry='01/20')
        self.assertContains(self.client.post(url, expired), 'expired')
        good = dict(bad_card, card_number='4242 4242 4242 4242')
        self.assertEqual(self.client.post(url, good).status_code, 302)
        self.assertEqual(Payment.objects.get().reference, 'Card ending 4242')

    def test_free_event_confirms_immediately(self):
        free = self.make_event('Free One', fee=0, days=6)
        r = self.client.post(reverse('register_event', args=[free.pk]), self.reg_data())
        reg = Registration.objects.get()
        self.assertEqual(reg.status, Registration.CONFIRMED)
        self.assertRedirects(r, reverse('receipt', args=[reg.payment.pk]))

    def test_capacity_enforced(self):
        ev = self.make_event('Tiny', capacity=1, days=7)
        self.client.post(reverse('register_event', args=[ev.pk]), self.reg_data())
        self.client.logout()
        self.client.login(username='other', password='pass12345')
        r = self.client.get(reverse('register_event', args=[ev.pk]))
        self.assertRedirects(r, reverse('event_detail', args=[ev.pk]))
        self.assertEqual(ev.registrations.count(), 1)

    def test_closed_and_past_events(self):
        past = self.make_event('Old', days=-3)
        r = self.client.get(reverse('register_event', args=[past.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Registration.objects.exists())

    def test_cancel_pending_then_register_again(self):
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg = Registration.objects.get()
        self.client.post(reverse('cancel_registration', args=[reg.pk]))
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.CANCELLED)
        self.assertEqual(self.event.seats_left, 2)
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.PENDING)
        self.assertEqual(Registration.objects.count(), 1)

    def test_other_students_data_is_private(self):
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg = Registration.objects.get()
        self.client.post(reverse('payment', args=[reg.pk]), self.pay_data())
        pay = Payment.objects.get()
        self.client.logout()
        self.client.login(username='other', password='pass12345')
        self.assertEqual(self.client.get(reverse('receipt', args=[pay.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('receipt_csv', args=[pay.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('registration_photo', args=[reg.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('payment', args=[reg.pk])).status_code, 404)

    def test_payment_requires_session(self):
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        reg = Registration.objects.get()
        s = self.client.session
        del s['checkout_reg']
        s.save()
        r = self.client.get(reverse('payment', args=[reg.pk]))
        self.assertRedirects(r, reverse('resume_payment', args=[reg.pk]), fetch_redirect_response=False)


class AdminRegistrationAndCsvTests(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='stu', password='pass12345')
        self.client.post(reverse('register_event', args=[self.event.pk]), self.reg_data())
        self.reg = Registration.objects.get()
        self.client.post(reverse('payment', args=[self.reg.pk]), self.pay_data())
        self.client.logout()
        self.client.login(username='boss', password='pass12345')

    def test_search_filter_and_csv_export(self):
        r = self.client.get(reverse('admin_registrations') + '?q=stu&status=CONFIRMED')
        self.assertContains(r, 'stu')
        r = self.client.get(reverse('admin_registrations') + '?q=nobody')
        self.assertContains(r, 'No registrations found')
        r = self.client.get(reverse('admin_registrations_csv') + f'?event={self.event.pk}')
        rows = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 2)
        r = self.client.get(reverse('admin_payments_csv'))
        self.assertEqual(len(list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))), 2)

    def test_csv_formula_injection_neutralised(self):
        from .views import safe_cell
        self.assertEqual(safe_cell('=1+1'), "'=1+1")
        self.assertEqual(safe_cell('@SUM(A1)'), "'@SUM(A1)")
        self.assertEqual(safe_cell('Normal'), 'Normal')

    def test_admin_update_and_delete_registration(self):
        data = {'name': 'stu', 'email': 'stu@x.com', 'phone': '9000000000', 'department': 'CSE', 'gender': 'Male', 'status': 'CANCELLED'}
        r = self.client.post(reverse('admin_registration_edit', args=[self.reg.pk]), data)
        self.assertRedirects(r, reverse('admin_registrations'))
        self.reg.refresh_from_db()
        self.assertEqual((self.reg.phone, self.reg.status), ('9000000000', 'CANCELLED'))
        self.assertEqual(self.reg.payment.status, Payment.REFUNDED)
        self.client.post(reverse('admin_registration_delete', args=[self.reg.pk]))
        self.assertFalse(Registration.objects.exists())
        self.assertFalse(Payment.objects.exists())   # cascade

    def test_cannot_confirm_without_payment(self):
        ev2 = self.make_event('Other', days=8)
        reg2 = Registration.objects.create(user=self.other, event=ev2, name='o', email='o@x.com', phone='1234567890',
                                           department='DS', gender='Male', photo='x.png')
        data = {'name': 'o', 'email': 'o@x.com', 'phone': '1234567890', 'department': 'DS', 'gender': 'Male', 'status': 'CONFIRMED'}
        r = self.client.post(reverse('admin_registration_edit', args=[reg2.pk]), data)
        self.assertContains(r, 'no payment record')

    def test_dashboard_revenue(self):
        r = self.client.get(reverse('admin_dashboard'))
        self.assertContains(r, '₹100')


class PublicTests(Base):
    def test_public_pages(self):
        for name in ('home', 'contact', 'upcoming_events', 'login', 'signup', 'password_reset'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse('event_detail', args=[self.event.pk])).status_code, 200)

    def test_search_api_and_cookie_session(self):
        self.make_event('Chess', days=9)
        r = self.client.get(reverse('api_events') + '?q=chess')
        data = r.json()
        self.assertEqual(data['count'], 1)
        self.assertIn('Chess', data['html'])
        # cookie
        r = self.client.get(reverse('upcoming_events') + f'?category={self.cat.pk}')
        self.assertEqual(r.cookies['last_category'].value, str(self.cat.pk))
        # session
        self.client.get(reverse('event_detail', args=[self.event.pk]))
        self.assertEqual(self.client.session['recent_events'], [self.event.pk])

    def test_free_paid_and_date_filters(self):
        self.make_event('Freebie', fee=0, days=9)
        self.assertEqual(self.client.get(reverse('api_events') + '?fee=free').json()['count'], 1)
        self.assertEqual(self.client.get(reverse('api_events') + '?fee=paid').json()['count'], 1)
        d = (self.today + timedelta(days=9)).isoformat()
        self.assertEqual(self.client.get(reverse('api_events') + f'?from={d}').json()['count'], 1)

    def test_username_check_and_duplicate_email(self):
        r = self.client.get(reverse('api_check_username') + '?username=STU').json()
        self.assertFalse(r['available'])
        self.assertTrue(self.client.get(reverse('api_check_username') + '?username=fresh').json()['available'])
        def data(email):
            return {'username': 'newbie', 'email': email, 'password1': 'Str0ngPass!9', 'password2': 'Str0ngPass!9',
                    'photo': SimpleUploadedFile('me.png', PNG, content_type='image/png')}
        r = self.client.post(reverse('signup'), data('stu@x.com'))
        self.assertContains(r, 'already exists')
        r = self.client.post(reverse('signup'), dict(data('new@x.com'), photo=''))
        self.assertContains(r, 'required')
        r = self.client.post(reverse('signup'), data('new@x.com'))
        self.assertRedirects(r, reverse('login'))
        self.assertTrue(Profile.objects.filter(user__username='newbie').exists())

    def test_remember_me_sets_session_expiry(self):
        self.client.post(reverse('login'), {'username': 'stu', 'password': 'pass12345', 'remember': '1'})
        self.assertGreater(self.client.session.get_expiry_age(), 60 * 60 * 24 * 10)
        self.client.logout()
        self.client.post(reverse('login'), {'username': 'stu', 'password': 'pass12345'})
        self.assertTrue(self.client.session.get_expire_at_browser_close())


class ProfilePhotoAndPaginationTests(Base):
    def test_profile_photo_on_dashboard_and_private(self):
        Profile.objects.create(user=self.student, photo=SimpleUploadedFile('p.png', PNG, content_type='image/png'))
        self.client.login(username='stu', password='pass12345')
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, reverse('profile_photo', args=[self.student.pk]))
        self.assertEqual(self.client.get(reverse('profile_photo', args=[self.student.pk])).status_code, 200)
        self.client.logout()
        self.client.login(username='other', password='pass12345')
        self.assertEqual(self.client.get(reverse('profile_photo', args=[self.student.pk])).status_code, 403)

    def test_admin_lists_are_paginated(self):
        for i in range(23):
            u = User.objects.create_user(f'u{i}', f'u{i}@x.com', 'x')
            Registration.objects.create(user=u, event=self.event, name=f'u{i}', email='a@a.com', phone='1234567890',
                                        department='DS', gender='Male', photo='x.png', status='PENDING')
            self.make_event(f'E{i}', days=i + 1)
        self.client.login(username='boss', password='pass12345')
        r = self.client.get(reverse('admin_registrations'))
        self.assertEqual(len(r.context['registrations']), 10)
        self.assertContains(r, 'page=2')
        r = self.client.get(reverse('admin_registrations') + '?status=PENDING&page=3')
        self.assertEqual(len(r.context['registrations']), 3)
        r = self.client.get(reverse('admin_events') + '?page=2')
        self.assertEqual(len(r.context['events']), 10)
        self.assertEqual(self.client.get(reverse('admin_events') + '?page=999').status_code, 200)
        r = self.client.get(reverse('admin_registrations') + '?status=active')
        self.assertEqual(r.context['page_obj'].paginator.count, 23)

    def test_dashboard_cards_link_to_pages(self):
        self.client.login(username='boss', password='pass12345')
        r = self.client.get(reverse('admin_dashboard'))
        for url in (reverse('admin_events'), reverse('admin_payments'),
                    reverse('admin_registrations') + '?status=PENDING', reverse('admin_registrations') + '?status=active'):
            self.assertContains(r, f'href="{url}"')

    def test_admin_dashboard_tables_are_paginated(self):
        for i in range(8):
            u = User.objects.create_user(f'd{i}', f'd{i}@x.com', 'x')
            Registration.objects.create(user=u, event=self.event, name=f'd{i}', email='a@a.com', phone='1234567890',
                                        department='DS', gender='Male', photo='x.png', status='PENDING')
            self.make_event(f'D{i}', days=i + 10)
        self.client.login(username='boss', password='pass12345')
        r = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(len(r.context['upcoming']), 5)
        self.assertEqual(len(r.context['recent_regs']), 5)
        self.assertContains(r, 'ev_page=2')
        r = self.client.get(reverse('admin_dashboard') + '?ev_page=2&reg_page=2')
        self.assertEqual(len(r.context['upcoming']), 4)        # 9 upcoming events -> 5 + 4
        self.assertEqual(len(r.context['recent_regs']), 3)     # 8 registrations -> 5 + 3
        self.assertEqual(self.client.get(reverse('admin_dashboard') + '?ev_page=999&reg_page=abc').status_code, 200)

    def test_student_can_add_and_change_profile_photo(self):
        self.client.login(username='stu', password='pass12345')
        self.assertContains(self.client.get(reverse('dashboard')), 'Upload photo')
        photo = SimpleUploadedFile('a.png', PNG, content_type='image/png')
        r = self.client.post(reverse('update_profile_photo'), {'photo': photo})
        self.assertRedirects(r, reverse('dashboard'))
        self.assertTrue(Profile.objects.filter(user=self.student).exists())
        self.assertContains(self.client.get(reverse('dashboard')), 'Change photo')
        photo = SimpleUploadedFile('b.png', PNG, content_type='image/png')
        self.client.post(reverse('update_profile_photo'), {'photo': photo})
        self.assertEqual(Profile.objects.filter(user=self.student).count(), 1)

    def test_profile_photo_rejects_non_image_and_admins(self):
        self.client.login(username='stu', password='pass12345')
        bad = SimpleUploadedFile('x.png', b'not an image at all', content_type='image/png')
        self.client.post(reverse('update_profile_photo'), {'photo': bad})
        self.assertFalse(Profile.objects.filter(user=self.student).exists())
        self.client.logout()
        self.client.login(username='boss', password='pass12345')
        good = SimpleUploadedFile('a.png', PNG, content_type='image/png')
        self.assertEqual(self.client.post(reverse('update_profile_photo'), {'photo': good}).status_code, 403)
