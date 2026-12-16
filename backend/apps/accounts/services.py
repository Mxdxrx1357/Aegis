"""Authentication business rules."""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import User

EMAIL_TAKEN_MESSAGE = "An account with this email already exists."


def register_user(*, email: str, password: str, full_name: str = "") -> User:
    """Create a new active user account.

    The email is stored in lowercase. Raises ``ValidationError`` with a
    ``message_dict`` when the email is already in use or the password fails
    Django's password validators.
    """
    email = (email or "").strip().lower()
    if not email:
        raise ValidationError({"email": "Email is required."})
    if User.objects.filter(email=email).exists():
        raise ValidationError({"email": EMAIL_TAKEN_MESSAGE})

    candidate = User(email=email, full_name=(full_name or "").strip())
    try:
        validate_password(password, user=candidate)
    except ValidationError as exc:
        raise ValidationError({"password": list(exc.messages)}) from exc

    try:
        with transaction.atomic():
            return User.objects.create_user(
                email=email,
                password=password,
                full_name=candidate.full_name,
            )
    except IntegrityError as exc:
        # Another request created the same email at the same time.
        raise ValidationError({"email": EMAIL_TAKEN_MESSAGE}) from exc
