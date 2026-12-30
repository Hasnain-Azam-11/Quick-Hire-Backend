from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from admin_panel.models import ServiceCategory
from . import services
from .models import Offer, ServiceRequest
from .permissions import (
    IsAssignedWorker,
    IsRequestClient,
    IsRequestParty,
    IsVerifiedFreelancer,
)
from .serializers import (
    FallbackDecisionSerializer,
    OfferAnonymousSerializer,
    OfferCreateSerializer,
    OpenServiceRequestSerializer,
    ReviewCreateSerializer,
    ReviewSerializer,
    ServiceCategoryPublicSerializer,
    ServiceRequestCreateSerializer,
    ServiceRequestDetailSerializer,
)


class PublicCategoryListView(generics.ListAPIView):
    queryset = ServiceCategory.objects.filter(is_active=True).order_by('name')
    serializer_class = ServiceCategoryPublicSerializer
    permission_classes = [permissions.AllowAny]
    http_method_names = ['get', 'head', 'options']


class ServiceRequestListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ServiceRequestCreateSerializer
        return ServiceRequestDetailSerializer

    def get_queryset(self):
        user = self.request.user
        qs = ServiceRequest.objects.select_related(
            'client__user',
            'category',
            'assigned_worker__client_profile__user',
        )

        role = self.request.query_params.get('role')
        if role == 'client':
            qs = qs.filter(client__user=user)
        elif role == 'worker':
            qs = qs.filter(assigned_worker__client_profile__user=user)
        else:
            qs = qs.filter(
                Q(client__user=user) | Q(assigned_worker__client_profile__user=user)
            )

        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)

        return qs

    def create(self, request, *args, **kwargs):
        try:
            client_profile = request.user.client_profile
        except ObjectDoesNotExist:
            raise PermissionDenied("Only users with a client profile can submit service requests.")

        in_serializer = ServiceRequestCreateSerializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        service_request = services.create_service_request(
            client_profile=client_profile,
            **in_serializer.validated_data,
        )
        out_serializer = ServiceRequestDetailSerializer(
            service_request,
            context={'request': request},
        )
        return Response(out_serializer.data, status=status.HTTP_201_CREATED)


class ServiceRequestDetailView(generics.RetrieveAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    serializer_class = ServiceRequestDetailSerializer
    permission_classes = [permissions.IsAuthenticated, IsRequestParty]
    http_method_names = ['get', 'head', 'options']


class ServiceRequestFallbackView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    serializer_class = FallbackDecisionSerializer
    permission_classes = [permissions.IsAuthenticated, IsRequestClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        in_serializer = self.get_serializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        updated_request = services.handle_fallback_decision(
            service_request=service_request,
            allow_freelancer=in_serializer.validated_data['allow_freelancer'],
            offered_price=in_serializer.validated_data.get('offered_price'),
        )
        out_serializer = ServiceRequestDetailSerializer(
            updated_request,
            context={'request': request},
        )
        return Response(out_serializer.data, status=status.HTTP_200_OK)


class ServiceRequestCancelView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsRequestClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        updated_request = services.cancel_service_request(service_request=service_request)
        out_serializer = ServiceRequestDetailSerializer(
            updated_request,
            context={'request': request},
        )
        return Response(out_serializer.data, status=status.HTTP_200_OK)


class OpenServiceRequestListView(generics.ListAPIView):
    serializer_class = OpenServiceRequestSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerifiedFreelancer]
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        worker_bio = self.request.user.client_profile.worker_bio
        if not worker_bio.category_id:
            return ServiceRequest.objects.none()

        pending_offer_exists = Offer.objects.filter(
            service_request=OuterRef('pk'),
            worker=worker_bio,
            status='pending',
        )
        return (
            ServiceRequest.objects.select_related('category')
            .filter(
                status='open_for_bids',
                city=worker_bio.city,
                category_id=worker_bio.category_id,
            )
            .exclude(client=worker_bio.client_profile)
            .annotate(has_pending_offer=Exists(pending_offer_exists))
        )


class ServiceRequestOfferListCreateView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return OfferCreateSerializer
        return OfferAnonymousSerializer

    def get_service_request(self):
        return get_object_or_404(
            ServiceRequest.objects.select_related('client__user', 'category'),
            pk=self.kwargs['pk'],
        )

    def get(self, request, *args, **kwargs):
        service_request = self.get_service_request()
        if service_request.client.user_id != request.user.id:
            raise PermissionDenied("Only the client who created this request can view its offers.")

        offers = service_request.offers.select_related('worker')
        serializer = OfferAnonymousSerializer(offers, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, *args, **kwargs):
        if not IsVerifiedFreelancer().has_permission(request, self):
            raise PermissionDenied(IsVerifiedFreelancer.message)

        service_request = self.get_service_request()
        in_serializer = OfferCreateSerializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        worker_bio = request.user.client_profile.worker_bio
        offer = services.submit_offer(
            service_request=service_request,
            worker_bio=worker_bio,
            proposed_price=in_serializer.validated_data.get('proposed_price'),
            message=in_serializer.validated_data.get('message', ''),
        )
        out_serializer = OfferAnonymousSerializer(offer)
        return Response(out_serializer.data, status=status.HTTP_201_CREATED)


class OfferAcceptView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsRequestClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        offer = get_object_or_404(
            Offer.objects.select_related('worker__client_profile__user'),
            pk=self.kwargs['offer_id'],
            service_request=service_request,
        )
        updated_request = services.accept_offer(
            service_request=service_request,
            offer=offer,
        )
        out_serializer = ServiceRequestDetailSerializer(
            updated_request,
            context={'request': request},
        )
        return Response(out_serializer.data, status=status.HTTP_200_OK)


class ServiceRequestStartView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsAssignedWorker]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        updated_request = services.start_service_request(service_request=service_request)
        out_serializer = ServiceRequestDetailSerializer(
            updated_request,
            context={'request': request},
        )
        return Response(out_serializer.data, status=status.HTTP_200_OK)


class ServiceRequestCompleteView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    permission_classes = [permissions.IsAuthenticated, IsAssignedWorker]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        updated_request, payment = services.complete_service_request(
            service_request=service_request
        )
        out_serializer = ServiceRequestDetailSerializer(
            updated_request,
            context={'request': request},
        )
        data = dict(out_serializer.data)
        data['payment_id'] = payment.id
        return Response(data, status=status.HTTP_200_OK)


class ServiceRequestReviewView(generics.GenericAPIView):
    queryset = ServiceRequest.objects.select_related(
        'client__user',
        'category',
        'assigned_worker__client_profile__user',
    )
    serializer_class = ReviewCreateSerializer
    permission_classes = [permissions.IsAuthenticated, IsRequestClient]
    http_method_names = ['post', 'head', 'options']

    def post(self, request, *args, **kwargs):
        service_request = self.get_object()
        in_serializer = self.get_serializer(data=request.data)
        in_serializer.is_valid(raise_exception=True)

        review = services.submit_review(
            service_request=service_request,
            rating=in_serializer.validated_data['rating'],
            comment=in_serializer.validated_data.get('comment', ''),
        )
        out_serializer = ReviewSerializer(review)
        return Response(out_serializer.data, status=status.HTTP_201_CREATED)
