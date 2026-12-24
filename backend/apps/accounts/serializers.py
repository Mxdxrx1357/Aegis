from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


class UserSerializer(serializers.ModelSerializer):
    """Public fields of a user account."""

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "email_verified",
            "two_factor_enabled",
            "date_joined",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SignupSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")

    def validate_email(self, value: str) -> str:
        email = value.strip().lower()
        if User.objects.filter(email=email).exists():
            raise serializers.ValidationError(
                "An account with this email already exists.",
                code="email_taken",
            )
        return email

    def validate(self, attrs: dict) -> dict:
        candidate = User(email=attrs["email"], full_name=attrs.get("full_name", ""))
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value: str) -> str:
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=200)
    token = serializers.CharField(max_length=200)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )
    new_password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )


class EmailVerifySerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class TwoFactorCodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)


class TwoFactorLoginSerializer(serializers.Serializer):
    challenge = serializers.CharField(max_length=200)
    code = serializers.CharField(max_length=20)


class TwoFactorDisableSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

from .sessions import describe_user_agent


class UserSessionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    device = serializers.SerializerMethodField()
    user_agent = serializers.CharField(read_only=True)
    ip_address = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    last_seen_at = serializers.DateTimeField(read_only=True)
    is_current = serializers.SerializerMethodField()

    def get_device(self, obj):
        return describe_user_agent(obj.user_agent)

    def get_is_current(self, obj):
        request = self.context.get("request")
        if request is None or not getattr(request, "session", None):
            return False
        return request.session.session_key == obj.session_key
