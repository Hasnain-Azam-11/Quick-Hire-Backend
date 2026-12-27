from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import (
    ObjectDoesNotExist,
    ValidationError as DjangoValidationError,
)
from django.db import transaction
from rest_framework import serializers

from .models import ClientProfile
from .utils import normalize_phone, validate_profile_picture_size


class ClientProfileSerializer(serializers.ModelSerializer):
    """Registration: creates a User and its ClientProfile in one atomic request."""

    username = serializers.CharField(
        write_only=True,
        max_length=150,
        validators=[UnicodeUsernameValidator()],
    )
    email = serializers.EmailField(write_only=True, max_length=254)
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(write_only=True, max_length=150)
    last_name = serializers.CharField(write_only=True, max_length=150)
    phone_number = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        max_length=25,
    )

    class Meta:
        model = ClientProfile
        fields = [
            'id', 'username', 'email', 'password', 'first_name', 'last_name',
            'phone_number', 'profile_picture', 'average_rating',
        ]
        read_only_fields = ['average_rating']

    def validate_username(self, value):
        username = value.strip()
        if User.objects.filter(username__iexact=username).exists():
            raise serializers.ValidationError("Username already taken.")
        return username

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Email already registered.")
        return email

    def validate_phone_number(self, value):
        try:
            phone = normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        if phone is not None and ClientProfile.objects.filter(phone_number=phone).exists():
            raise serializers.ValidationError("Phone number already registered.")
        return phone

    def validate_profile_picture(self, value):
        try:
            return validate_profile_picture_size(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        password = attrs.get('password')
        if password:
            temp_user = User(
                username=attrs.get('username', ''),
                email=attrs.get('email', ''),
                first_name=attrs.get('first_name', ''),
                last_name=attrs.get('last_name', ''),
            )
            try:
                validate_password(password, user=temp_user)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'password': list(exc.messages)})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        username = validated_data.pop('username')
        email = validated_data.pop('email')
        password = validated_data.pop('password')
        first_name = validated_data.pop('first_name')
        last_name = validated_data.pop('last_name')

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
        )
        return ClientProfile.objects.create(user=user, **validated_data)


class LoginSerializer(serializers.Serializer):
    """Authenticates a user via email or phone_number + password."""

    email = serializers.EmailField(required=False)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=25)
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs.get('email')
        raw_phone = attrs.get('phone_number')
        password = attrs.get('password')

        normalized_phone = None
        if raw_phone is not None:
            try:
                normalized_phone = normalize_phone(raw_phone)
            except ValueError as exc:
                raise serializers.ValidationError({'phone_number': str(exc)})

        if not (email or normalized_phone):
            raise serializers.ValidationError(
                "Provide either email or phone_number to log in."
            )

        user = None
        if email:
            user = User.objects.filter(email__iexact=email.strip()).first()
        elif normalized_phone:
            profile = ClientProfile.objects.select_related('user').filter(
                phone_number=normalized_phone
            ).first()
            user = profile.user if profile else None

        if user is None or not user.check_password(password):
            raise serializers.ValidationError("Invalid credentials.")

        if not user.is_active:
            raise serializers.ValidationError("This account is inactive.")

        attrs['user'] = user
        return attrs


class MeSerializer(serializers.ModelSerializer):
    """The logged-in user's own profile: fields from User + ClientProfile."""

    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.EmailField(source='user.email')
    first_name = serializers.CharField(source='user.first_name')
    last_name = serializers.CharField(source='user.last_name')
    phone_number = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        max_length=25,
    )
    worker_bio_id = serializers.SerializerMethodField()
    worker_type = serializers.SerializerMethodField()
    verification_status = serializers.SerializerMethodField()

    class Meta:
        model = ClientProfile
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'phone_number', 'profile_picture', 'average_rating',
            'created_at', 'worker_bio_id', 'worker_type', 'verification_status',
        ]
        read_only_fields = ['average_rating', 'created_at']

    def validate_email(self, value):
        email = value.strip().lower()
        own_user = self.instance.user
        if User.objects.filter(email__iexact=email).exclude(pk=own_user.pk).exists():
            raise serializers.ValidationError("Email already registered.")
        return email

    def validate_phone_number(self, value):
        try:
            phone = normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        if (
            phone is not None
            and ClientProfile.objects.filter(phone_number=phone).exclude(pk=self.instance.pk).exists()
        ):
            raise serializers.ValidationError("Phone number already registered.")
        return phone

    def validate_profile_picture(self, value):
        try:
            return validate_profile_picture_size(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    @transaction.atomic
    def update(self, instance, validated_data):
        user_data = validated_data.pop('user', {})

        user = instance.user
        for key, value in user_data.items():
            setattr(user, key, value)
        user.save()

        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()

        return instance

    def _get_worker_bio(self, obj):
        try:
            return obj.worker_bio
        except ObjectDoesNotExist:
            return None

    def get_worker_bio_id(self, obj):
        bio = self._get_worker_bio(obj)
        return bio.id if bio else None

    def get_worker_type(self, obj):
        bio = self._get_worker_bio(obj)
        return bio.worker_type if bio else None

    def get_verification_status(self, obj):
        bio = self._get_worker_bio(obj)
        return bio.verification_status if bio else None
