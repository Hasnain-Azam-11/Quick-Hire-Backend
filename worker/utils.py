import re

CNIC_DIGITS_REGEX = re.compile(r'^\d{13}$')

ALLOWED_CITIES = {
    'karachi': 'Karachi',
    'lahore': 'Lahore',
    'islamabad': 'Islamabad',
    'rawalpindi': 'Rawalpindi',
    'faisalabad': 'Faisalabad',
    'multan': 'Multan',
    'peshawar': 'Peshawar',
    'quetta': 'Quetta',
}


def normalize_cnic(value):
    """
    Normalizes Pakistani CNIC to XXXXX-XXXXXXX-X (13 digits).
    Accepts with or without dashes/spaces; raises ValueError if invalid.
    """
    if value is None:
        raise ValueError("CNIC is required.")

    digits = re.sub(r'[\s-]+', '', str(value))
    if not CNIC_DIGITS_REGEX.match(digits):
        raise ValueError("CNIC must be 13 digits (format: 12345-1234567-1).")

    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def normalize_city(value):
    """
    Validates and normalizes city name against ALLOWED_CITIES.
    Ignores case and surrounding spaces; returns canonical spelling.
    """
    cleaned = str(value).strip() if value is not None else ''
    if not cleaned:
        raise ValueError("City cannot be blank.")

    canonical = ALLOWED_CITIES.get(cleaned.lower())
    if canonical is None:
        allowed_list = ", ".join(ALLOWED_CITIES.values())
        raise ValueError(f"Unsupported city. Choose one of: {allowed_list}.")

    return canonical
