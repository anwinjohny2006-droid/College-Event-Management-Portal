import re
from datetime import date

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Category, Event, Payment, Profile, Registration

MAX_PHOTO_SIZE = 2 * 1024 * 1024  # 2 MB

# first bytes of real image files (so renaming a .exe to .jpg is rejected)
IMAGE_SIGNATURES = (b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n', b'RIFF')


def style(form, skip=()):
    """Give every widget the shared `form-control` css class."""
    for name, field in form.fields.items():
        if name in skip:
            continue
        css = field.widget.attrs.get('class', '')
        field.widget.attrs['class'] = (css + ' form-control').strip()


def validate_photo(photo):
    """Shared by sign-up and registration: type, size and real-image check."""
    if photo and hasattr(photo, 'content_type'):
        if not photo.name.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
            raise forms.ValidationError('Only JPG, JPEG, PNG and WEBP images are allowed.')
        if photo.size > MAX_PHOTO_SIZE:
            raise forms.ValidationError('Photo must not exceed 2 MB.')
        head = photo.read(12)
        photo.seek(0)
        is_webp = head[:4] == b'RIFF' and head[8:12] == b'WEBP'
        if not (head.startswith(IMAGE_SIGNATURES[:2]) or is_webp):
            raise forms.ValidationError('This file is not a valid image.')
    return photo


# ==================================================================
# SIGN-UP
# ==================================================================
class SignupForm(UserCreationForm):
    email = forms.EmailField(help_text='Used for payment receipts.')
    photo = forms.FileField(
        label='Your photo',
        widget=forms.ClearableFileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp', 'id': 'id_photo'}),
        help_text='JPG, PNG or WEBP, max 2 MB. Shown on your dashboard.',
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'photo', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self, skip=('photo',))
        self.fields['photo'].widget.attrs['class'] = 'form-control file-input'

    def clean_photo(self):
        return validate_photo(self.cleaned_data.get('photo'))

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            Profile.objects.create(user=user, photo=self.cleaned_data['photo'])
        return user

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email


class ProfilePhotoForm(forms.Form):
    """Add / change the photo shown on the student dashboard."""
    photo = forms.FileField(widget=forms.ClearableFileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp'}))

    def clean_photo(self):
        return validate_photo(self.cleaned_data.get('photo'))


# ==================================================================
# ADMIN: CATEGORY
# ==================================================================
class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'icon', 'description']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self)


# ==================================================================
# ADMIN: EVENT
# ==================================================================
class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            'title', 'category', 'event_date', 'start_time', 'venue',
            'registration_deadline', 'fee', 'capacity', 'description',
        ]
        widgets = {
            'event_date': forms.DateInput(attrs={'type': 'date'}),
            'registration_deadline': forms.DateInput(attrs={'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self)
        self.fields['fee'].widget.attrs.update({'min': 0, 'step': '0.01'})
        self.fields['capacity'].widget.attrs.update({'min': 1})

    def clean_title(self):
        return self.cleaned_data['title'].strip()

    def clean_capacity(self):
        capacity = self.cleaned_data['capacity']
        if capacity < 1:
            raise forms.ValidationError('Capacity must be at least 1.')
        # cannot shrink below the number of people already registered
        if self.instance.pk and capacity < self.instance.seats_taken:
            raise forms.ValidationError(
                f'{self.instance.seats_taken} students are already registered; capacity cannot be lower.'
            )
        return capacity

    def clean(self):
        data = super().clean()
        event_date, deadline = data.get('event_date'), data.get('registration_deadline')
        if event_date and deadline and deadline > event_date:
            self.add_error('registration_deadline', 'Deadline cannot be after the event date.')
        # duplicate event check (same title on same date) with a friendly message
        title, category = data.get('title'), data.get('category')
        if title and event_date:
            dup = Event.objects.filter(title__iexact=title, event_date=event_date)
            if self.instance.pk:
                dup = dup.exclude(pk=self.instance.pk)
            if dup.exists():
                self.add_error('title', 'An event with this title already exists on that date.')
        if event_date and not self.instance.pk and event_date < timezone.localdate():
            self.add_error('event_date', 'New events cannot be scheduled in the past.')
        return data


# ==================================================================
# STUDENT: REGISTRATION
# ==================================================================
class RegistrationForm(forms.ModelForm):
    """
    `name` is fetched from the logged-in account and is read-only –
    the student cannot type a different name.
    """

    class Meta:
        model = Registration
        fields = ['name', 'email', 'phone', 'department', 'gender', 'photo']
        widgets = {
            'photo': forms.ClearableFileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp', 'id': 'id_photo'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user is not None and not self.instance.pk:
            self.initial['name'] = user.get_full_name() or user.username
            self.initial['email'] = user.email
        self.fields['name'].disabled = True        # always taken from the account
        self.fields['name'].help_text = 'Fetched automatically from your account.'
        self.fields['department'].choices = [('', 'Select your department')] + Registration.DEPARTMENT_CHOICES
        self.fields['gender'].choices = [('', 'Select gender')] + Registration.GENDER_CHOICES
        self.fields['phone'].widget.attrs.update({'maxlength': 10, 'inputmode': 'numeric', 'placeholder': '10-digit mobile number'})
        self.fields['photo'].label = 'Your photo'
        style(self, skip=('photo',))
        self.fields['photo'].widget.attrs['class'] = 'form-control file-input'

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        if not re.fullmatch(r'[0-9]{10}', phone):
            raise forms.ValidationError('Phone number must be exactly 10 digits.')
        return phone

    def clean_photo(self):
        return validate_photo(self.cleaned_data.get('photo'))


class AdminRegistrationForm(forms.ModelForm):
    """Admin can correct details and change the status of a registration."""

    class Meta:
        model = Registration
        fields = ['name', 'email', 'phone', 'department', 'gender', 'status']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self)

    def clean_status(self):
        status = self.cleaned_data['status']
        if status == Registration.CONFIRMED and not hasattr(self.instance, 'payment'):
            raise forms.ValidationError('Cannot confirm a registration that has no payment record.')
        return status


# ==================================================================
# STUDENT: PAYMENT (simulated gateway - no real money is moved)
# ==================================================================
BANKS = [
    ('', 'Select your bank'),
    ('SBI', 'State Bank of India'),
    ('HDFC', 'HDFC Bank'),
    ('ICICI', 'ICICI Bank'),
    ('AXIS', 'Axis Bank'),
    ('CANARA', 'Canara Bank'),
    ('FEDERAL', 'Federal Bank'),
]


def luhn_ok(number):
    total, alt = 0, False
    for ch in reversed(number):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


class PaymentForm(forms.Form):
    method = forms.ChoiceField(
        choices=[(Payment.UPI, 'UPI'), (Payment.CARD, 'Card'), (Payment.NETBANKING, 'Net Banking')],
        widget=forms.RadioSelect,
        initial=Payment.UPI,
    )
    upi_id = forms.CharField(required=False, label='UPI ID', widget=forms.TextInput(attrs={'placeholder': 'name@bank'}))
    card_name = forms.CharField(required=False, label='Name on card', max_length=60)
    card_number = forms.CharField(
        required=False, label='Card number', max_length=23,
        widget=forms.TextInput(attrs={'placeholder': '4242 4242 4242 4242', 'inputmode': 'numeric'}),
    )
    expiry = forms.CharField(required=False, label='Expiry (MM/YY)', max_length=5, widget=forms.TextInput(attrs={'placeholder': 'MM/YY'}))
    cvv = forms.CharField(required=False, label='CVV', max_length=3, widget=forms.PasswordInput(attrs={'placeholder': '•••'}, render_value=False))
    bank = forms.ChoiceField(required=False, choices=BANKS)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self, skip=('method',))

    def clean(self):
        data = super().clean()
        method = data.get('method')

        if method == Payment.UPI:
            upi = (data.get('upi_id') or '').strip()
            if not re.fullmatch(r'[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}', upi):
                self.add_error('upi_id', 'Enter a valid UPI ID, e.g. name@okbank.')
            data['reference'] = upi

        elif method == Payment.CARD:
            number = re.sub(r'\s+', '', data.get('card_number') or '')
            if not (number.isdigit() and len(number) == 16 and luhn_ok(number)):
                self.add_error('card_number', 'Enter a valid 16-digit card number.')
            if not (data.get('card_name') or '').strip():
                self.add_error('card_name', 'Enter the name on the card.')
            exp = (data.get('expiry') or '').strip()
            m = re.fullmatch(r'(0[1-9]|1[0-2])/([0-9]{2})', exp)
            if not m:
                self.add_error('expiry', 'Use the format MM/YY.')
            else:
                month, year = int(m.group(1)), 2000 + int(m.group(2))
                today = date.today()
                if (year, month) < (today.year, today.month):
                    self.add_error('expiry', 'This card has expired.')
            if not re.fullmatch(r'[0-9]{3}', data.get('cvv') or ''):
                self.add_error('cvv', 'CVV must be 3 digits.')
            data['reference'] = f'Card ending {number[-4:]}' if number else ''

        elif method == Payment.NETBANKING:
            bank = data.get('bank')
            if not bank:
                self.add_error('bank', 'Please choose your bank.')
            data['reference'] = dict(BANKS).get(bank, '')

        return data
