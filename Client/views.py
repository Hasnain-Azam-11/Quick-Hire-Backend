from django.core.exceptions import ObjectDoesNotExist
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import ClientProfile
from .serializer import ClientProfileSerializer, LoginSerializer, MeSerializer


class ClientRegistrationView(generics.CreateAPIView):
    queryset = ClientProfile.objects.all()
    serializer_class = ClientProfileSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client_profile = serializer.save()

        refresh = RefreshToken.for_user(client_profile.user)
        return Response(
            {
                'id': client_profile.id,
                'username': client_profile.user.username,
                'email': client_profile.user.email,
                'phone_number': client_profile.phone_number,
                'profile_picture': serializer.data.get('profile_picture'),
                'average_rating': serializer.data.get('average_rating'),
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'client_profile_id': client_profile.id,
                'worker_bio_id': None,
                'is_worker': False,
            },
            status=status.HTTP_201_CREATED,
        )


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        try:
            client = self.request.user.client_profile
        except ObjectDoesNotExist:
            raise PermissionDenied("Client Profile does not exists")
        return client


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']

        refresh = RefreshToken.for_user(user)

        try:
            client_profile = user.client_profile
        except ObjectDoesNotExist:
            client_profile = None

        try:
            worker_bio = client_profile.worker_bio if client_profile else None
        except ObjectDoesNotExist:
            worker_bio = None

        admin_roles = list(user.groups.values_list('name', flat=True))

        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'username': user.username,
            'email': user.email,
            'client_profile_id': client_profile.id if client_profile else None,
            'worker_bio_id': worker_bio.id if worker_bio else None,
            'is_worker': worker_bio is not None,
            'worker_type': worker_bio.worker_type if worker_bio else None,
            'verification_status': worker_bio.verification_status if worker_bio else None,
            'is_verified': worker_bio.is_verified if worker_bio else False,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
            'admin_roles': admin_roles,
        })


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get('refresh')
        if not refresh_token:
            return Response(
                {'detail': 'Refresh token is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            token = RefreshToken(refresh_token)
            if int(token['user_id']) != request.user.id:
                return Response(
                    {'detail': 'Token does not belong to the current user.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            token.blacklist()
        except TokenError:
            return Response(
                {'detail': 'Invalid or expired refresh token.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_205_RESET_CONTENT)
