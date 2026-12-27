import re

MAX_PROFILE_PICTURE_SIZE = 2 * 1024 * 1024  # 2 MB
PAKISTAN_MOBILE_REGEX = re.compile(r'^03\d{9}$')


def normalize_phone(value):
    """
    Normalizes Pakistani mobile numbers to 03XXXXXXXXX format.
    - Empty/blank or None values return None (stored as NULL in DB).
    - Removes spaces and dashes.
    - Converts +92, 0092, and 92 prefixes to 0.
    - Raises ValueError if the resulting number does not match 03XXXXXXXXX.
    """
    if value is None:
        return None

    cleaned = re.sub(r'[\s-]+', '', str(value))
    if not cleaned:
        return None

    if cleaned.startswith('+92'):
        cleaned = '0' + cleaned[3:]
    elif cleaned.startswith('0092'):
        cleaned = '0' + cleaned[4:]
    elif cleaned.startswith('92'):
        cleaned = '0' + cleaned[2:]

    if not PAKISTAN_MOBILE_REGEX.match(cleaned):
        raise ValueError("Phone number must be a valid Pakistani mobile number (03XXXXXXXXX).")

    return cleaned


def validate_profile_picture_size(image):
    """Rejects uploaded profile pictures larger than 2 MB."""
    if image and image.size > MAX_PROFILE_PICTURE_SIZE:
        raise ValueError("Profile picture size must not exceed 2 MB.")
    return image
