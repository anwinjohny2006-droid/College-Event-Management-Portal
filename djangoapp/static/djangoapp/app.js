/* =========================================================
   app.js – client-side behaviour (vanilla JavaScript)
   Covers: variables, functions, loops, events, DOM manipulation,
           form validation and the Fetch API (AJAX).
   Every feature is also validated again on the server (Django forms),
   so the site still works if JavaScript is disabled.
   ========================================================= */

'use strict';

/* ---------- small helpers ---------- */
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function showError(input, message) {
    clearError(input);
    input.classList.add('invalid');
    input.classList.remove('valid');
    const div = document.createElement('div');
    div.className = 'js-error';
    div.textContent = message;
    input.insertAdjacentElement('afterend', div);
}

function clearError(input) {
    input.classList.remove('invalid');
    const next = input.nextElementSibling;
    if (next && next.classList.contains('js-error')) next.remove();
}

function debounce(fn, delay = 300) {
    let timer;
    return (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => fn(...args), delay);
    };
}

/* ---------- 1. mobile navigation toggle ---------- */
(function navToggle() {
    const button = $('#navToggle');
    const links = $('#navLinks');
    if (!button || !links) return;
    button.addEventListener('click', () => links.classList.toggle('open'));
})();


/* ---------- 2. events page: live search with fetch() ---------- */
(function liveEventFilter() {
    const form = $('#filterForm');
    const results = $('#eventResults');
    if (!form || !results) return;

    const countBadge = $('#eventCount');
    let controller = null;

    async function load() {
        const params = new URLSearchParams(new FormData(form));
        // remove empty values so the URL stays tidy
        for (const [key, value] of Array.from(params.entries())) {
            if (value === '') params.delete(key);
        }
        if (controller) controller.abort();          // cancel the previous request
        controller = new AbortController();
        results.classList.add('loading');
        try {
            const response = await fetch(`${form.dataset.api}?${params}`, {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                signal: controller.signal,
            });
            if (!response.ok) throw new Error('Request failed');
            const data = await response.json();
            results.innerHTML = data.html;
            if (countBadge) countBadge.textContent = `${data.count} event${data.count === 1 ? '' : 's'}`;
            history.replaceState(null, '', `${form.action}?${params}`);
        } catch (err) {
            if (err.name !== 'AbortError') results.innerHTML = '<div class="card empty">Could not load events. Please try again.</div>';
        } finally {
            results.classList.remove('loading');
        }
    }

    form.addEventListener('submit', (e) => { e.preventDefault(); load(); });
    $$('select, input[type=date], input[type=checkbox]', form).forEach((el) => el.addEventListener('change', load));
    $('#q', form).addEventListener('input', debounce(load, 300));
})();


/* ---------- 3. sign-up: username availability (fetch) + validation ---------- */
(function signupForm() {
    const form = $('#signupForm');
    if (!form) return;
    const username = $('#id_username', form);
    const status = $('#usernameStatus');
    const email = $('#id_email', form);
    const pw1 = $('#id_password1', form);
    const pw2 = $('#id_password2', form);
    const photo = $('#id_photo', form);
    const preview = $('#photoPreview');
    let usernameOk = true;

    photo.addEventListener('change', () => {
        clearError(photo);
        const file = photo.files[0];
        if (!file) { preview.classList.remove('show'); return; }
        if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { showError(photo, 'Only JPG, PNG or WEBP images are allowed.'); photo.value = ''; preview.classList.remove('show'); return; }
        if (file.size > 2 * 1024 * 1024) { showError(photo, 'Photo must not exceed 2 MB.'); photo.value = ''; preview.classList.remove('show'); return; }
        preview.src = URL.createObjectURL(file);
        preview.classList.add('show');
    });

    const checkUsername = debounce(async () => {
        const value = username.value.trim();
        if (value.length === 0) { status.textContent = ''; return; }
        try {
            const response = await fetch(`${form.dataset.checkUrl}?username=${encodeURIComponent(value)}`);
            const data = await response.json();
            usernameOk = data.available;
            status.textContent = data.message;
            status.className = data.available ? 'js-ok' : 'js-error';
            username.classList.toggle('valid', data.available);
            username.classList.toggle('invalid', !data.available);
        } catch (err) { /* network problem: let the server decide on submit */ }
    }, 350);
    username.addEventListener('input', checkUsername);

    form.addEventListener('submit', (e) => {
        let ok = true;
        [username, email, photo, pw1, pw2].forEach(clearError);
        if (!photo.files.length) { showError(photo, 'Please upload your photo.'); ok = false; }
        if (!usernameOk) { showError(username, 'Please choose another username.'); ok = false; }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim())) { showError(email, 'Enter a valid email address.'); ok = false; }
        if (pw1.value.length < 8) { showError(pw1, 'Password must be at least 8 characters.'); ok = false; }
        if (pw1.value !== pw2.value) { showError(pw2, 'Passwords do not match.'); ok = false; }
        if (!ok) e.preventDefault();
    });
})();


/* ---------- 4. event registration form: validation + photo preview ---------- */
(function registrationForm() {
    const form = $('#registrationForm');
    if (!form) return;
    const phone = $('#id_phone', form);
    const email = $('#id_email', form);
    const dept = $('#id_department', form);
    const gender = $('#id_gender', form);
    const photo = $('#id_photo', form);
    const preview = $('#photoPreview');
    const MAX_BYTES = 2 * 1024 * 1024;
    const ALLOWED = ['image/jpeg', 'image/png', 'image/webp'];

    // only digits in the phone box
    phone.addEventListener('input', () => { phone.value = phone.value.replace(/\D/g, '').slice(0, 10); });

    photo.addEventListener('change', () => {
        clearError(photo);
        const file = photo.files[0];
        if (!file) { preview.classList.remove('show'); return; }
        if (!ALLOWED.includes(file.type)) { showError(photo, 'Only JPG, PNG or WEBP images are allowed.'); photo.value = ''; preview.classList.remove('show'); return; }
        if (file.size > MAX_BYTES) { showError(photo, 'Photo must not exceed 2 MB.'); photo.value = ''; preview.classList.remove('show'); return; }
        preview.src = URL.createObjectURL(file);
        preview.classList.add('show');
    });

    form.addEventListener('submit', (e) => {
        let ok = true;
        [phone, email, dept, gender, photo].forEach(clearError);
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim())) { showError(email, 'Enter a valid email address.'); ok = false; }
        if (!/^\d{10}$/.test(phone.value)) { showError(phone, 'Phone number must be exactly 10 digits.'); ok = false; }
        if (!dept.value) { showError(dept, 'Please select your department.'); ok = false; }
        if (!gender.value) { showError(gender, 'Please select your gender.'); ok = false; }
        if (!photo.files.length) { showError(photo, 'Please upload your photo.'); ok = false; }
        if (!ok) {
            e.preventDefault();
            const first = $('.invalid', form);
            if (first) first.focus();
        }
    });
})();


/* ---------- 5. payment form: method tabs + card validation ---------- */
(function paymentForm() {
    const form = $('#paymentForm');
    if (!form) return;
    const radios = $$('input[name=method]', form);
    const panels = $$('.method-panel', form);

    function showPanel() {
        const chosen = radios.find((r) => r.checked);
        const method = chosen ? chosen.value : 'UPI';
        panels.forEach((p) => p.classList.toggle('show', p.dataset.method === method));
    }
    radios.forEach((r) => r.addEventListener('change', showPanel));
    showPanel();

    const card = $('#id_card_number', form);
    const expiry = $('#id_expiry', form);
    const cvv = $('#id_cvv', form);

    // format "4242424242424242" -> "4242 4242 4242 4242"
    card.addEventListener('input', () => {
        const digits = card.value.replace(/\D/g, '').slice(0, 16);
        card.value = digits.replace(/(.{4})/g, '$1 ').trim();
    });
    expiry.addEventListener('input', () => {
        let v = expiry.value.replace(/\D/g, '').slice(0, 4);
        if (v.length > 2) v = v.slice(0, 2) + '/' + v.slice(2);
        expiry.value = v;
    });
    cvv.addEventListener('input', () => { cvv.value = cvv.value.replace(/\D/g, '').slice(0, 3); });

    function luhn(number) {          // card number checksum
        let sum = 0;
        let alternate = false;
        for (let i = number.length - 1; i >= 0; i--) {
            let digit = parseInt(number[i], 10);
            if (alternate) { digit *= 2; if (digit > 9) digit -= 9; }
            sum += digit;
            alternate = !alternate;
        }
        return sum % 10 === 0;
    }

    form.addEventListener('submit', (e) => {
        const method = (radios.find((r) => r.checked) || {}).value;
        let ok = true;
        $$('.form-control', form).forEach(clearError);

        if (method === 'UPI') {
            const upi = $('#id_upi_id', form);
            if (!/^[\w.\-]{2,}@[A-Za-z]{2,}$/.test(upi.value.trim())) { showError(upi, 'Enter a valid UPI ID, e.g. name@okbank.'); ok = false; }
        } else if (method === 'CARD') {
            const digits = card.value.replace(/\s/g, '');
            if (digits.length !== 16 || !luhn(digits)) { showError(card, 'Enter a valid 16-digit card number.'); ok = false; }
            if (!$('#id_card_name', form).value.trim()) { showError($('#id_card_name', form), 'Enter the name on the card.'); ok = false; }
            const m = expiry.value.match(/^(0[1-9]|1[0-2])\/(\d{2})$/);
            const now = new Date();
            if (!m) { showError(expiry, 'Use the format MM/YY.'); ok = false; }
            else if (2000 + parseInt(m[2], 10) < now.getFullYear() ||
                     (2000 + parseInt(m[2], 10) === now.getFullYear() && parseInt(m[1], 10) < now.getMonth() + 1)) {
                showError(expiry, 'This card has expired.'); ok = false;
            }
            if (!/^\d{3}$/.test(cvv.value)) { showError(cvv, 'CVV must be 3 digits.'); ok = false; }
        } else if (method === 'NETBANKING') {
            const bank = $('#id_bank', form);
            if (!bank.value) { showError(bank, 'Please choose your bank.'); ok = false; }
        }
        if (!ok) e.preventDefault();
    });
})();


/* ---------- 6. admin event form: date sanity checks ---------- */
(function adminEventForm() {
    const form = $('#adminForm');
    const eventDate = form && $('#id_event_date', form);
    const deadline = form && $('#id_registration_deadline', form);
    if (!eventDate || !deadline) return;

    // the deadline can never be later than the event date
    function syncMax() { if (eventDate.value) deadline.max = eventDate.value; }
    eventDate.addEventListener('change', () => {
        syncMax();
        if (!deadline.value) {                       // suggest "day before the event"
            const d = new Date(eventDate.value);
            d.setDate(d.getDate() - 1);
            deadline.value = d.toISOString().slice(0, 10);
        }
    });
    syncMax();

    form.addEventListener('submit', (e) => {
        clearError(deadline);
        if (eventDate.value && deadline.value && deadline.value > eventDate.value) {
            showError(deadline, 'Deadline cannot be after the event date.');
            e.preventDefault();
        }
        const fee = $('#id_fee', form);
        if (fee && parseFloat(fee.value) < 0) { showError(fee, 'Fee cannot be negative.'); e.preventDefault(); }
    });
})();
