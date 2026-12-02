"""
python manage.py seed_data

Creates demo data so the project can be shown straight away:
admin + student accounts, categories, events (dates relative to today),
registrations with photos, and payments.  Safe to run more than once.
"""
import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from djangoapp.models import Category, Event, Payment, Profile, Registration

ADMIN = ('admin', 'admin@college.edu', 'Admin@12345')
STUDENTS = [
    ('anwin_j', 'anwin@gmail.com', 'Student@123', '8289830795', 'DS', 'Male', (49, 92, 204)),
    ('janavi', 'janavi@gmail.com', 'Student@123', '7896541238', 'STAT', 'Female', (214, 96, 134)),
    ('sariga', 'sariga@gmail.com', 'Student@123', '7896321453', 'DS', 'Female', (46, 150, 120)),
    ('nikhil', 'nikhil@gmail.com', 'Student@123', '8289830796', 'CSE', 'Male', (220, 140, 40)),
    ('ann', 'ann2006@gmail.com', 'Student@123', '9245268585', 'CSE', 'Female', (130, 86, 190)),
    ('reign', 'reign@gmail.com', 'Student@123', '8586898585', 'LAW', 'Male', (60, 70, 90)),
]

# (title, category, days from today, time, venue, fee, capacity, description)
EVENTS = [
    ('Mini Militia', 'Gaming', 9, '09:00', 'Room 121', 100, 32, 'Classic 6v6 arena shooter tournament. Bring your own phone.'),
    ('E-Race', 'Gaming', 12, '11:00', 'Room 121', 150, 24, 'Racing league on consoles with time-trial qualifiers.'),
    ('E-Football', 'Gaming', 13, '14:00', 'Room 122', 150, 16, 'Knockout 1v1 football tournament.'),
    ('GTA Showdown', 'Gaming', 14, '10:00', 'Room 121', 0, 20, 'Free-to-enter fun event with prizes.'),
    ('Basketball', 'Sports', 10, '16:00', 'Main Court', 200, 40, '5-a-side inter-department basketball.'),
    ('Football', 'Sports', 12, '16:30', 'Football Ground', 250, 66, '7-a-side football league with finals on the same day.'),
    ('Cricket', 'Sports', 13, '09:00', 'Cricket Ground', 300, 80, 'T10 tournament, teams of 8.'),
    ('Badminton', 'Sports', 16, '10:00', 'Indoor Stadium', 120, 30, 'Singles and doubles.'),
    ('Chess Open', 'Gaming', 20, '10:00', 'Library Hall', 50, 40, 'Rapid chess, 10+0.'),
    ('Freshers Football (past)', 'Sports', -12, '16:00', 'Football Ground', 0, 40, 'Last month\'s warm-up match.'),
]


def avatar(rgb, letter):
    """Coloured avatar PNG so demo photos exist without any download.
    Uses Pillow when installed, otherwise a tiny pure-python PNG writer."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return _plain_avatar(rgb)
    img = Image.new('RGB', (320, 320), rgb)
    draw = ImageDraw.Draw(img)
    draw.ellipse((100, 60, 220, 180), fill=(255, 255, 255))
    draw.ellipse((50, 200, 270, 420), fill=(255, 255, 255))
    try:
        font = ImageFont.load_default(size=80)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((160, 120), letter.upper(), fill=rgb, font=font, anchor='mm')
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


def _plain_avatar(rgb, size=160):
    import struct
    import zlib
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            head = (x - 80) ** 2 + (y - 60) ** 2 < 30 ** 2
            body = (x - 80) ** 2 + (y - 150) ** 2 < 60 ** 2
            row += bytes((255, 255, 255) if head or body else rgb)
        rows.append(bytes(row))

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


class Command(BaseCommand):
    help = 'Create demo data'

    def handle(self, *args, **opts):
        today = timezone.localdate()

        admin, created = User.objects.get_or_create(username=ADMIN[0], defaults={'email': ADMIN[1]})
        if created:
            admin.set_password(ADMIN[2])
        admin.is_staff = admin.is_superuser = True
        admin.save()

        cats = {}
        for name, icon, desc in [
            ('Gaming', '🎮', 'E-sports and tournament action across exciting games.'),
            ('Sports', '🏆', 'Cricket, football, basketball and many other sports.'),
        ]:
            cats[name], _ = Category.objects.get_or_create(name=name, defaults={'icon': icon, 'description': desc})

        events = {}
        for title, cat, days, time, venue, fee, cap, desc in EVENTS:
            d = today + timedelta(days=days)
            events[title], _ = Event.objects.get_or_create(
                title=title, event_date=d,
                defaults=dict(category=cats[cat], start_time=time, venue=venue, fee=Decimal(fee),
                              capacity=cap, description=desc, registration_deadline=d - timedelta(days=1),
                              created_by=admin))

        users = []
        for username, email, pw, phone, dept, gender, rgb in STUDENTS:
            u, created = User.objects.get_or_create(username=username, defaults={'email': email})
            if created:
                u.set_password(pw)
                u.save()
            if not Profile.objects.filter(user=u).exists():
                prof = Profile(user=u)
                prof.photo.save(f'{u.username}.png', ContentFile(avatar(rgb, u.username[0])), save=False)
                prof.save()
            users.append((u, phone, dept, gender, rgb))

        plan = [  # (student index, event title, paid?)
            (0, 'Mini Militia', True), (0, 'Cricket', False), (1, 'E-Football', True),
            (1, 'Badminton', True), (2, 'Cricket', True), (3, 'Mini Militia', True),
            (4, 'GTA Showdown', True), (5, 'Football', False), (2, 'Basketball', True),
            (1, 'Mini Militia', True), (2, 'Mini Militia', True), (4, 'Basketball', True), (3, 'Football', True),
            (0, 'Football', True), (1, 'Chess Open', True), (2, 'Chess Open', False), (3, 'E-Race', True),
            (4, 'Badminton', True), (5, 'Cricket', True),
        ]
        for idx, title, paid in plan:
            u, phone, dept, gender, rgb = users[idx]
            ev = events[title]
            if Registration.objects.filter(user=u, event=ev).exists():
                continue
            reg = Registration(user=u, event=ev, name=u.username, email=u.email, phone=phone,
                               department=dept, gender=gender, status=Registration.PENDING)
            reg.photo.save(f'{u.username}.png', ContentFile(avatar(rgb, u.username[0])), save=False)
            reg.save()
            if paid:
                Payment.objects.create(
                    registration=reg, amount=ev.fee,
                    method=Payment.FREE if ev.fee == 0 else Payment.UPI,
                    reference='' if ev.fee == 0 else f'{u.username}@okbank',
                    transaction_id=Payment.new_transaction_id())
                reg.status = Registration.CONFIRMED
                reg.save(update_fields=['status'])

        self.stdout.write(self.style.SUCCESS('Demo data ready.'))
        self.stdout.write(f'  Admin   : {ADMIN[0]} / {ADMIN[2]}')
        self.stdout.write('  Student : anwin_j / Student@123  (also janavi, sariga, nikhil, ann, reign)')
