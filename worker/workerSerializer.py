from rest_framework import serializers

from admin_panel.models import ServiceCategory
from .models import WorkerBio
from .utils import normalize_city, normalize_cnic


class WorkerBioCreateSerializer(serializers.ModelSerializer):
    """Worker application: creates a pending WorkerBio for Super Admin review."""

    cnic = serializers.CharField(max_length=20)
    category = serializers.PrimaryKeyRelatedField(
        queryset=ServiceCategory.objects.filter(is_active=True),
        required=True,
    )
    city = serializers.CharField(max_length=100, required=True)
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = WorkerBio
        fields = [
            'id', 'cnic', 'age', 'gender', 'city', 'area',
            'category', 'category_name', 'years_of_experience', 'bio',
            'worker_type', 'verification_status', 'is_verified',
            'is_available', 'average_rating', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'category_name', 'worker_type', 'verification_status',
            'is_verified', 'is_available', 'average_rating',
            'created_at', 'updated_at',
        ]

    def validate_cnic(self, value):
        try:
            normalized = normalize_cnic(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        if WorkerBio.objects.filter(cnic=normalized).exists():
            raise serializers.ValidationError("A worker with this CNIC already exists.")
        return normalized

    def validate_city(self, value):
        try:
            return normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_area(self, value):
        return value.strip() if value else ''

    def validate(self, attrs):
        age = attrs.get('age')
        experience = attrs.get('years_of_experience', 0)
        if age is not None and experience > age - 14:
            raise serializers.ValidationError({
                'years_of_experience': f"Years of experience cannot exceed {age - 14} for age {age}."
            })
        return attrs


class WorkerBioMeSerializer(serializers.ModelSerializer):
    """Logged-in worker's own profile (GET / PATCH /worker/bio/me/)."""

    cnic = serializers.CharField(max_length=20, required=False)
    category = serializers.PrimaryKeyRelatedField(
        queryset=ServiceCategory.objects.filter(is_active=True),
        required=False,
    )
    city = serializers.CharField(max_length=100, required=False)
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = WorkerBio
        fields = [
            'id', 'cnic', 'age', 'gender', 'city', 'area',
            'category', 'category_name', 'years_of_experience', 'bio',
            'worker_type', 'verification_status', 'is_verified',
            'is_available', 'monthly_salary', 'average_rating',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'category_name', 'worker_type', 'verification_status',
            'is_verified', 'is_available', 'monthly_salary', 'average_rating',
            'created_at', 'updated_at',
        ]

    def validate_cnic(self, value):
        try:
            normalized = normalize_cnic(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        if self.instance and self.instance.is_verified and normalized != self.instance.cnic:
            raise serializers.ValidationError("CNIC cannot be changed after verification.")

        qs = WorkerBio.objects.filter(cnic=normalized)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A worker with this CNIC already exists.")
        return normalized

    def validate_category(self, value):
        if self.instance and self.instance.is_verified and value != self.instance.category:
            raise serializers.ValidationError("Category cannot be changed after verification.")
        return value

    def validate_city(self, value):
        try:
            normalized = normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        if self.instance and self.instance.is_verified and normalized != self.instance.city:
            raise serializers.ValidationError("City cannot be changed after verification.")
        return normalized

    def validate_area(self, value):
        return value.strip() if value else ''

    def validate(self, attrs):
        age = attrs.get('age', self.instance.age if self.instance else None)
        experience = attrs.get(
            'years_of_experience',
            self.instance.years_of_experience if self.instance else 0,
        )
        if age is not None and experience > age - 14:
            raise serializers.ValidationError({
                'years_of_experience': f"Years of experience cannot exceed {age - 14} for age {age}."
            })
        return attrs


class WorkerAvailabilitySerializer(serializers.ModelSerializer):
    """Allows verified Team Members to toggle Online / On Leave availability."""

    is_available = serializers.BooleanField(required=True)

    class Meta:
        model = WorkerBio
        fields = ['id', 'is_available', 'worker_type', 'updated_at']
        read_only_fields = ['id', 'worker_type', 'updated_at']

    def validate(self, attrs):
        if 'is_available' not in attrs:
            raise serializers.ValidationError({'is_available': 'This field is required.'})
        return attrs
