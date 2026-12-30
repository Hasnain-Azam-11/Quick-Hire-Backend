from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Client.models import ClientProfile
from admin_panel.models import ServiceCategory
from finance.models import Payment
from worker.models import WorkerBio
from .models import Offer, Review, ServiceRequest


class CategoryListTests(APITestCase):
    url = '/hiring/categories/'

    def setUp(self):
        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            description='Pipe and tap repairs',
            pro_fixed_price=Decimal('1200.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_cleaning = ServiceCategory.objects.create(
            name='Cleaning',
            slug='cleaning',
            description='Home deep cleaning',
            pro_fixed_price=Decimal('3000.00'),
            price_unit='flat',
            is_active=True,
        )
        self.cat_inactive = ServiceCategory.objects.create(
            name='Archived Service',
            slug='archived-service',
            description='No longer offered',
            pro_fixed_price=Decimal('500.00'),
            price_unit='flat',
            is_active=False,
        )

    def test_public_get_returns_only_active_categories_ordered_by_name(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        names = [item['name'] for item in res.data]
        self.assertEqual(names, ['Cleaning', 'Plumbing'])

    def test_response_includes_exact_expected_fields(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        first = res.data[0]
        self.assertEqual(
            set(first.keys()),
            {'id', 'name', 'slug', 'description', 'pro_fixed_price', 'price_unit'},
        )
        self.assertEqual(first['slug'], 'cleaning')
        self.assertEqual(first['pro_fixed_price'], '3000.00')
        self.assertEqual(first['price_unit'], 'flat')

    def test_authenticated_user_can_list_categories(self):
        user = User.objects.create_user(
            username='cat_client',
            email='cat_client@quickhire.pk',
            password='QuickHire@2026!',
        )
        self.client.force_authenticate(user=user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 2)

    def test_post_method_not_allowed(self):
        res = self.client.post(
            self.url,
            {'name': 'New', 'slug': 'new', 'pro_fixed_price': '1000.00', 'price_unit': 'flat'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ServiceRequestTests(APITestCase):
    list_create_url = '/hiring/requests/'

    def setUp(self):
        self.password = 'QuickHire@2026!'
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_inactive = ServiceCategory.objects.create(
            name='Inactive Cat',
            slug='inactive-cat',
            pro_fixed_price=Decimal('1000.00'),
            price_unit='flat',
            is_active=False,
        )

        # Client
        self.client_user = User.objects.create_user(
            username='client_ahmed',
            email='ahmed@quickhire.pk',
            password=self.password,
            first_name='Ahmed',
            last_name='Khan',
        )
        self.client_profile = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03001112233',
        )

        # Team Worker 1 (Lahore, Plumbing)
        self.team1_user = User.objects.create_user(
            username='team_ali',
            email='ali@quickhire.pk',
            password=self.password,
            first_name='Ali',
            last_name='Raza',
        )
        team1_cp = ClientProfile.objects.create(user=self.team1_user, phone_number='03002223344')
        self.team1_bio = WorkerBio.objects.create(
            client_profile=team1_cp,
            category=self.cat_plumbing,
            cnic='35202-1111111-1',
            age=29,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            is_available=True,
            monthly_salary=Decimal('45000.00'),
        )

        # Team Worker 2 (Lahore, Plumbing)
        self.team2_user = User.objects.create_user(
            username='team_bilal',
            email='bilal@quickhire.pk',
            password=self.password,
            first_name='Bilal',
            last_name='Tariq',
        )
        team2_cp = ClientProfile.objects.create(user=self.team2_user, phone_number='03003334455')
        self.team2_bio = WorkerBio.objects.create(
            client_profile=team2_cp,
            category=self.cat_plumbing,
            cnic='35202-2222222-2',
            age=31,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            is_available=True,
            monthly_salary=Decimal('45000.00'),
        )

        # Freelancer (Lahore, Plumbing)
        self.free_user = User.objects.create_user(
            username='free_usman',
            email='usman@quickhire.pk',
            password=self.password,
            first_name='Usman',
            last_name='Ali',
        )
        free_cp = ClientProfile.objects.create(user=self.free_user, phone_number='03004445566')
        self.free_bio = WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat_plumbing,
            cnic='35202-3333333-3',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
            is_available=True,
        )

        self.pro_payload = {
            'category': self.cat_plumbing.id,
            'tier': 'pro',
            'description': 'Kitchen sink pipe leaking',
            'city': '  lahore ',
            'area': 'DHA Phase 5',
            'address': 'House 12, Street 4, Sector K',
            'scheduled_date': str(self.today),
            'scheduled_time': '14:00:00',
            'payment_method': 'cash',
        }

    def test_pro_request_auto_assigns_least_busy_team_member(self):
        # Give team1 an existing task today so team2 has fewer tasks (0 vs 1)
        ServiceRequest.objects.create(
            client=self.client_profile,
            category=self.cat_plumbing,
            assigned_worker=self.team1_bio,
            tier='pro',
            description='Earlier job',
            city='Lahore',
            area='Gulberg',
            address='House 1',
            scheduled_date=self.today,
            scheduled_time=time(10, 0),
            payment_method='cash',
            agreed_price=Decimal('1500.00'),
            price_unit='hour',
            status='assigned',
        )

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'assigned')
        self.assertEqual(res.data['city'], 'Lahore')
        self.assertEqual(res.data['agreed_price'], '1500.00')
        self.assertIsNone(res.data['offered_price'])
        self.assertEqual(res.data['assigned_worker'], self.team2_bio.id)
        self.assertEqual(res.data['worker_name'], 'Bilal Tariq')

        req = ServiceRequest.objects.get(pk=res.data['id'])
        self.assertIsNone(req.assigned_by)
        self.assertIsNotNone(req.assigned_at)

    def test_pro_request_sets_waiting_fallback_when_all_team_busy_or_unavailable(self):
        self.team1_bio.is_available = False
        self.team1_bio.save()
        self.team2_bio.is_available = False
        self.team2_bio.save()

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'waiting_client_fallback')
        self.assertIsNone(res.data['assigned_worker'])
        self.assertEqual(res.data['agreed_price'], '1500.00')

    def test_pro_request_never_assigns_client_to_themselves(self):
        # Make team2 unavailable, and log in as team1 to book a Pro job in Lahore/Plumbing
        self.team2_bio.is_available = False
        self.team2_bio.save()

        self.client.force_authenticate(user=self.team1_user)
        res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'waiting_client_fallback')
        self.assertIsNone(res.data['assigned_worker'])

    def test_pro_request_never_auto_assigns_freelancer(self):
        # Even though free_bio is verified & available in Lahore/Plumbing, Pro must NOT auto-assign them
        self.team1_bio.is_available = False
        self.team1_bio.save()
        self.team2_bio.is_available = False
        self.team2_bio.save()

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'waiting_client_fallback')
        self.assertIsNone(res.data['assigned_worker'])

    def test_freelancer_request_opens_bidding_with_timeout(self):
        self.client.force_authenticate(user=self.client_user)
        payload = {
            **self.pro_payload,
            'tier': 'freelancer',
            'offered_price': '1100.00',
            'scheduled_date': str(self.tomorrow),
        }
        res = self.client.post(self.list_create_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'open_for_bids')
        self.assertEqual(res.data['offered_price'], '1100.00')
        self.assertIsNone(res.data['agreed_price'])
        self.assertIsNone(res.data['assigned_worker'])
        self.assertIsNotNone(res.data['timeout_alert_at'])

    def test_freelancer_request_without_offered_price_rejected(self):
        self.client.force_authenticate(user=self.client_user)
        payload = {**self.pro_payload, 'tier': 'freelancer'}
        res = self.client.post(self.list_create_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('offered_price', res.data)

    def test_invalid_city_inactive_category_and_past_date_rejected(self):
        self.client.force_authenticate(user=self.client_user)

        r_city = self.client.post(self.list_create_url, {**self.pro_payload, 'city': 'Sialkot'}, format='json')
        self.assertEqual(r_city.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', r_city.data)

        r_cat = self.client.post(
            self.list_create_url,
            {**self.pro_payload, 'category': self.cat_inactive.id},
            format='json',
        )
        self.assertEqual(r_cat.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', r_cat.data)

        past = self.today - timedelta(days=1)
        r_date = self.client.post(
            self.list_create_url,
            {**self.pro_payload, 'scheduled_date': str(past)},
            format='json',
        )
        self.assertEqual(r_date.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('scheduled_date', r_date.data)

    def test_contact_masking_hides_phone_numbers_and_cnic(self):
        self.client.force_authenticate(user=self.client_user)
        create_res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        req_id = create_res.data['id']

        for user in [self.client_user, self.team1_user]:
            self.client.force_authenticate(user=user)
            detail_res = self.client.get(f'/hiring/requests/{req_id}/')
            self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
            raw_str = str(detail_res.data)
            self.assertNotIn('03001112233', raw_str)
            self.assertNotIn('03002223344', raw_str)
            self.assertNotIn('35202-1111111-1', raw_str)
            self.assertNotIn('phone_number', detail_res.data)

    def test_list_requests_scoped_to_client_and_assigned_worker_with_filters(self):
        self.client.force_authenticate(user=self.client_user)
        pro_res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        free_res = self.client.post(
            self.list_create_url,
            {**self.pro_payload, 'tier': 'freelancer', 'offered_price': '1000.00'},
            format='json',
        )
        self.assertEqual(pro_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(free_res.status_code, status.HTTP_201_CREATED)

        # Client sees both requests; status filter narrows down
        c_list = self.client.get(self.list_create_url)
        self.assertEqual(len(c_list.data), 2)
        c_open = self.client.get(f'{self.list_create_url}?role=client&status=open_for_bids')
        self.assertEqual(len(c_open.data), 1)

        # Assigned worker (team1) sees only the 1 assigned Pro task
        self.client.force_authenticate(user=self.team1_user)
        w_list = self.client.get(f'{self.list_create_url}?role=worker')
        self.assertEqual(len(w_list.data), 1)
        self.assertEqual(w_list.data[0]['id'], pro_res.data['id'])

        # Unrelated user sees empty list
        self.client.force_authenticate(user=self.free_user)
        other_list = self.client.get(self.list_create_url)
        self.assertEqual(other_list.data, [])

    def test_detail_access_control_allows_parties_blocks_outsiders(self):
        self.client.force_authenticate(user=self.client_user)
        create_res = self.client.post(self.list_create_url, self.pro_payload, format='json')
        detail_url = f"/hiring/requests/{create_res.data['id']}/"

        # Owning Client -> 200
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        # Assigned Worker (team1) -> 200
        self.client.force_authenticate(user=self.team1_user)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        # Outsider -> 403 Forbidden
        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_and_admin_without_client_profile_rejected(self):
        r_unauth = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(r_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        admin_only = User.objects.create_user(
            username='admin_no_cp',
            email='anc@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.client.force_authenticate(user=admin_only)
        r_no_cp = self.client.post(self.list_create_url, self.pro_payload, format='json')
        self.assertEqual(r_no_cp.status_code, status.HTTP_403_FORBIDDEN)


class ServiceRequestFallbackTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-repair-fb',
            description='AC service',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        self.owner_user = User.objects.create_user(
            username='fb_owner',
            email='fb_owner@quickhire.pk',
            first_name='Bilal',
            last_name='Khan',
            password=self.password,
        )
        self.owner_cp = ClientProfile.objects.create(
            user=self.owner_user,
            phone_number='03005556677',
        )

        self.other_user = User.objects.create_user(
            username='fb_other',
            email='fb_other@quickhire.pk',
            password=self.password,
        )
        self.other_cp = ClientProfile.objects.create(
            user=self.other_user,
            phone_number='03008889900',
        )

        self.fallback_req = ServiceRequest.objects.create(
            client=self.owner_cp,
            category=self.cat_ac,
            tier='pro',
            description='Split AC cooling issue',
            city='Lahore',
            area='Model Town',
            address='House 45, Block C',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(11, 0),
            payment_method='cash',
            offered_price=None,
            agreed_price=self.cat_ac.pro_fixed_price,
            price_unit=self.cat_ac.price_unit,
            status='waiting_client_fallback',
        )
        self.fallback_url = f'/hiring/requests/{self.fallback_req.id}/fallback/'

    def test_client_accepts_fallback_opens_bidding_with_default_price(self):
        self.client.force_authenticate(user=self.owner_user)
        before = timezone.now()
        res = self.client.post(
            self.fallback_url,
            {'allow_freelancer': True},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'open_for_bids')
        self.assertTrue(res.data['allow_freelancer_fallback'])
        self.assertEqual(res.data['offered_price'], '2500.00')
        self.assertIsNone(res.data['agreed_price'])
        self.assertIsNotNone(res.data['timeout_alert_at'])

        self.fallback_req.refresh_from_db()
        self.assertEqual(self.fallback_req.status, 'open_for_bids')
        self.assertTrue(self.fallback_req.allow_freelancer_fallback)
        self.assertEqual(self.fallback_req.offered_price, Decimal('2500.00'))
        self.assertIsNone(self.fallback_req.agreed_price)
        self.assertGreaterEqual(
            self.fallback_req.timeout_alert_at,
            before + timedelta(minutes=14),
        )

    def test_client_accepts_fallback_with_custom_offered_price(self):
        self.client.force_authenticate(user=self.owner_user)
        res = self.client.post(
            self.fallback_url,
            {'allow_freelancer': True, 'offered_price': '1800.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'open_for_bids')
        self.assertTrue(res.data['allow_freelancer_fallback'])
        self.assertEqual(res.data['offered_price'], '1800.00')
        self.assertIsNone(res.data['agreed_price'])

    def test_client_declines_fallback_cancels_request(self):
        self.client.force_authenticate(user=self.owner_user)
        res = self.client.post(
            self.fallback_url,
            {'allow_freelancer': False},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'cancelled')
        self.assertFalse(res.data['allow_freelancer_fallback'])
        self.assertIsNone(res.data['timeout_alert_at'])

        self.fallback_req.refresh_from_db()
        self.assertEqual(self.fallback_req.status, 'cancelled')

    def test_fallback_rejected_when_status_not_waiting_fallback(self):
        self.client.force_authenticate(user=self.owner_user)
        for bad_status in ['open_for_bids', 'assigned', 'cancelled']:
            self.fallback_req.status = bad_status
            self.fallback_req.save(update_fields=['status'])
            res = self.client.post(
                self.fallback_url,
                {'allow_freelancer': True},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_owner_and_unauthenticated_rejected(self):
        r_unauth = self.client.post(
            self.fallback_url,
            {'allow_freelancer': True},
            format='json',
        )
        self.assertEqual(r_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.other_user)
        r_other = self.client.post(
            self.fallback_url,
            {'allow_freelancer': True},
            format='json',
        )
        self.assertEqual(r_other.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_payload_and_get_method_rejected(self):
        self.client.force_authenticate(user=self.owner_user)

        r_missing = self.client.post(self.fallback_url, {}, format='json')
        self.assertEqual(r_missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('allow_freelancer', r_missing.data)

        r_bad_price = self.client.post(
            self.fallback_url,
            {'allow_freelancer': True, 'offered_price': '0.00'},
            format='json',
        )
        self.assertEqual(r_bad_price.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('offered_price', r_bad_price.data)

        r_get = self.client.get(self.fallback_url)
        self.assertEqual(r_get.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ServiceRequestCancelTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_elec = ServiceCategory.objects.create(
            name='Electrician',
            slug='electrician-cancel',
            pro_fixed_price=Decimal('1800.00'),
            price_unit='flat',
            is_active=True,
        )

        self.owner_user = User.objects.create_user(
            username='cancel_owner',
            email='cancel_owner@quickhire.pk',
            first_name='Zain',
            last_name='Malik',
            password=self.password,
        )
        self.owner_cp = ClientProfile.objects.create(
            user=self.owner_user,
            phone_number='03011112233',
        )

        self.other_user = User.objects.create_user(
            username='cancel_other',
            email='cancel_other@quickhire.pk',
            password=self.password,
        )
        self.other_cp = ClientProfile.objects.create(
            user=self.other_user,
            phone_number='03012223344',
        )

        self.worker_user = User.objects.create_user(
            username='cancel_worker',
            email='cancel_worker@quickhire.pk',
            password=self.password,
        )
        worker_cp = ClientProfile.objects.create(
            user=self.worker_user,
            phone_number='03013334455',
        )
        self.worker_bio = WorkerBio.objects.create(
            client_profile=worker_cp,
            category=self.cat_elec,
            cnic='35202-7777777-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.worker2_user = User.objects.create_user(
            username='cancel_worker2',
            email='cancel_worker2@quickhire.pk',
            password=self.password,
        )
        worker2_cp = ClientProfile.objects.create(
            user=self.worker2_user,
            phone_number='03014445566',
        )
        self.worker2_bio = WorkerBio.objects.create(
            client_profile=worker2_cp,
            category=self.cat_elec,
            cnic='35202-8888888-2',
            age=30,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

    def _make_request(self, status_val, assigned_worker=None, timeout=None):
        return ServiceRequest.objects.create(
            client=self.owner_cp,
            category=self.cat_elec,
            assigned_worker=assigned_worker,
            tier='freelancer',
            description='Fix wiring in lounge',
            city='Lahore',
            area='Johar Town',
            address='House 10, Block A',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(14, 0),
            payment_method='cash',
            offered_price=Decimal('1500.00'),
            status=status_val,
            timeout_alert_at=timeout,
        )

    def test_client_can_cancel_before_work_starts(self):
        self.client.force_authenticate(user=self.owner_user)
        for st, worker in [
            ('waiting_client_fallback', None),
            ('open_for_bids', None),
            ('assigned', self.worker_bio),
        ]:
            req = self._make_request(
                status_val=st,
                assigned_worker=worker,
                timeout=timezone.now() + timedelta(minutes=15),
            )
            res = self.client.post(f'/hiring/requests/{req.id}/cancel/', format='json')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data['status'], 'cancelled')
            self.assertIsNone(res.data['timeout_alert_at'])

            req.refresh_from_db()
            self.assertEqual(req.status, 'cancelled')
            self.assertIsNone(req.timeout_alert_at)

    def test_cancel_rejects_pending_offers(self):
        req = self._make_request(
            status_val='open_for_bids',
            timeout=timezone.now() + timedelta(minutes=15),
        )
        pending_offer = Offer.objects.create(
            service_request=req,
            worker=self.worker_bio,
            proposed_price=Decimal('1400.00'),
            message='I can do it today',
            status='pending',
        )
        withdrawn_offer = Offer.objects.create(
            service_request=req,
            worker=self.worker2_bio,
            proposed_price=Decimal('1600.00'),
            status='withdrawn',
        )

        self.client.force_authenticate(user=self.owner_user)
        res = self.client.post(f'/hiring/requests/{req.id}/cancel/', format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        pending_offer.refresh_from_db()
        withdrawn_offer.refresh_from_db()
        self.assertEqual(pending_offer.status, 'rejected')
        self.assertEqual(withdrawn_offer.status, 'withdrawn')

    def test_cancel_rejected_when_in_progress_completed_or_already_cancelled(self):
        self.client.force_authenticate(user=self.owner_user)
        for bad_status in ['in_progress', 'completed', 'cancelled']:
            req = self._make_request(status_val=bad_status, assigned_worker=self.worker_bio)
            res = self.client.post(f'/hiring/requests/{req.id}/cancel/', format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_owner_assigned_worker_and_unauthenticated_rejected(self):
        req = self._make_request(status_val='assigned', assigned_worker=self.worker_bio)
        url = f'/hiring/requests/{req.id}/cancel/'

        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.worker_user)
        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_get_method_not_allowed(self):
        req = self._make_request(status_val='open_for_bids')
        self.client.force_authenticate(user=self.owner_user)
        res = self.client.get(f'/hiring/requests/{req.id}/cancel/')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class OpenRequestsListTests(APITestCase):
    url = '/hiring/open-requests/'

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-open',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-open',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        # Client
        self.client_user = User.objects.create_user(
            username='open_client',
            email='open_client@quickhire.pk',
            first_name='Hassan',
            last_name='Raza',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03021112233',
        )

        # Verified Freelancer (Lahore, Plumbing)
        self.free_user = User.objects.create_user(
            username='open_free',
            email='open_free@quickhire.pk',
            password=self.password,
        )
        self.free_cp = ClientProfile.objects.create(
            user=self.free_user,
            phone_number='03022223344',
        )
        self.free_bio = WorkerBio.objects.create(
            client_profile=self.free_cp,
            category=self.cat_plumbing,
            cnic='35202-1212121-1',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Second Verified Freelancer (Lahore, Plumbing)
        self.free2_user = User.objects.create_user(
            username='open_free2',
            email='open_free2@quickhire.pk',
            password=self.password,
        )
        free2_cp = ClientProfile.objects.create(
            user=self.free2_user,
            phone_number='03023334455',
        )
        self.free2_bio = WorkerBio.objects.create(
            client_profile=free2_cp,
            category=self.cat_plumbing,
            cnic='35202-2323232-2',
            age=31,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Verified Team Member (Lahore, Plumbing)
        self.team_user = User.objects.create_user(
            username='open_team',
            email='open_team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(
            user=self.team_user,
            phone_number='03024445566',
        )
        WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat_plumbing,
            cnic='35202-3434343-3',
            age=29,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

        # Pending & Rejected Freelancers
        self.pending_user = User.objects.create_user(
            username='open_pending',
            email='open_pending@quickhire.pk',
            password=self.password,
        )
        pending_cp = ClientProfile.objects.create(
            user=self.pending_user,
            phone_number='03025556677',
        )
        WorkerBio.objects.create(
            client_profile=pending_cp,
            category=self.cat_plumbing,
            cnic='35202-4545454-4',
            age=25,
            city='Lahore',
            worker_type='freelancer',
            verification_status='pending',
            is_verified=False,
        )

        self.rejected_user = User.objects.create_user(
            username='open_rejected',
            email='open_rejected@quickhire.pk',
            password=self.password,
        )
        rejected_cp = ClientProfile.objects.create(
            user=self.rejected_user,
            phone_number='03026667788',
        )
        WorkerBio.objects.create(
            client_profile=rejected_cp,
            category=self.cat_plumbing,
            cnic='35202-5656565-5',
            age=26,
            city='Lahore',
            worker_type='freelancer',
            verification_status='rejected',
            is_verified=False,
        )

    def _make_req(
        self,
        *,
        client=None,
        category=None,
        city='Lahore',
        tier='freelancer',
        status_val='open_for_bids',
        allow_fallback=False,
        address='House 99-B, Secret Street, DHA',
    ):
        return ServiceRequest.objects.create(
            client=client or self.client_cp,
            category=category or self.cat_plumbing,
            tier=tier,
            description='Fix leaking kitchen pipe',
            city=city,
            area='DHA Phase 5',
            address=address,
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(10, 30),
            payment_method='cash',
            offered_price=Decimal('1300.00'),
            status=status_val,
            allow_freelancer_fallback=allow_fallback,
        )

    def test_verified_freelancer_sees_only_matching_open_requests(self):
        match_freelancer = self._make_req()
        match_fallback = self._make_req(tier='pro', allow_fallback=True)
        # Non-matching requests
        self._make_req(city='Karachi')
        self._make_req(category=self.cat_ac)
        self._make_req(status_val='waiting_client_fallback')
        self._make_req(status_val='assigned')
        self._make_req(status_val='cancelled')
        self._make_req(client=self.free_cp)  # Freelancer's own request

        self.client.force_authenticate(user=self.free_user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_ids = {item['id'] for item in res.data}
        self.assertEqual(returned_ids, {match_freelancer.id, match_fallback.id})

    def test_privacy_masking_hides_address_and_client_contact(self):
        self._make_req(address='House 99-B, Secret Street, DHA')
        self.client.force_authenticate(user=self.free_user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        item = res.data[0]
        self.assertEqual(item['city'], 'Lahore')
        self.assertEqual(item['area'], 'DHA Phase 5')

        for forbidden_key in ['address', 'client', 'client_name', 'phone_number', 'email']:
            self.assertNotIn(forbidden_key, item)
        raw = str(item)
        self.assertNotIn('Secret Street', raw)
        self.assertNotIn('03021112233', raw)
        self.assertNotIn('Hassan', raw)

    def test_has_pending_offer_flag_reflects_freelancer_bid(self):
        req_with_my_bid = self._make_req()
        req_with_other_bid = self._make_req()
        req_with_withdrawn = self._make_req()

        Offer.objects.create(
            service_request=req_with_my_bid,
            worker=self.free_bio,
            proposed_price=Decimal('1400.00'),
            status='pending',
        )
        Offer.objects.create(
            service_request=req_with_other_bid,
            worker=self.free2_bio,
            proposed_price=Decimal('1350.00'),
            status='pending',
        )
        Offer.objects.create(
            service_request=req_with_withdrawn,
            worker=self.free_bio,
            proposed_price=Decimal('1500.00'),
            status='withdrawn',
        )

        self.client.force_authenticate(user=self.free_user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        by_id = {item['id']: item['has_pending_offer'] for item in res.data}
        self.assertTrue(by_id[req_with_my_bid.id])
        self.assertFalse(by_id[req_with_other_bid.id])
        self.assertFalse(by_id[req_with_withdrawn.id])

    def test_team_member_cannot_browse_open_requests(self):
        self.client.force_authenticate(user=self.team_user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_unverified_pending_rejected_and_plain_client_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.pending_user, self.rejected_user, self.client_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)

    def test_post_method_not_allowed(self):
        self.client.force_authenticate(user=self.free_user)
        res = self.client.post(self.url, {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ServiceRequestOfferTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-offers',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-offers',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        # Owning Client
        self.client_user = User.objects.create_user(
            username='offer_client',
            email='offer_client@quickhire.pk',
            first_name='Usman',
            last_name='Tariq',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03031112233',
        )

        # Another Client
        self.other_client_user = User.objects.create_user(
            username='offer_other_client',
            email='offer_other@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.other_client_user,
            phone_number='03032223344',
        )

        # Matching Verified Freelancer (Lahore, Plumbing)
        self.free1_user = User.objects.create_user(
            username='offer_free1',
            email='offer_free1@quickhire.pk',
            first_name='Kamran',
            last_name='Siddiqui',
            password=self.password,
        )
        self.free1_cp = ClientProfile.objects.create(
            user=self.free1_user,
            phone_number='03033334455',
        )
        self.free1_bio = WorkerBio.objects.create(
            client_profile=self.free1_cp,
            category=self.cat_plumbing,
            cnic='35202-6161616-1',
            age=30,
            city='Lahore',
            years_of_experience=6,
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
            average_rating=Decimal('4.75'),
        )

        # Second Matching Verified Freelancer
        self.free2_user = User.objects.create_user(
            username='offer_free2',
            email='offer_free2@quickhire.pk',
            first_name='Salman',
            last_name='Mirza',
            password=self.password,
        )
        free2_cp = ClientProfile.objects.create(
            user=self.free2_user,
            phone_number='03034445566',
        )
        self.free2_bio = WorkerBio.objects.create(
            client_profile=free2_cp,
            category=self.cat_plumbing,
            cnic='35202-7171717-2',
            age=26,
            city='Lahore',
            years_of_experience=3,
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
            average_rating=Decimal('4.20'),
        )

        # Wrong-city Verified Freelancer (Karachi, Plumbing)
        self.karachi_user = User.objects.create_user(
            username='offer_karachi',
            email='offer_karachi@quickhire.pk',
            password=self.password,
        )
        karachi_cp = ClientProfile.objects.create(
            user=self.karachi_user,
            phone_number='03035556677',
        )
        WorkerBio.objects.create(
            client_profile=karachi_cp,
            category=self.cat_plumbing,
            cnic='35202-8181818-3',
            age=28,
            city='Karachi',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Wrong-category Verified Freelancer (Lahore, AC Repair)
        self.ac_user = User.objects.create_user(
            username='offer_ac',
            email='offer_ac@quickhire.pk',
            password=self.password,
        )
        ac_cp = ClientProfile.objects.create(
            user=self.ac_user,
            phone_number='03036667788',
        )
        WorkerBio.objects.create(
            client_profile=ac_cp,
            category=self.cat_ac,
            cnic='35202-9191919-4',
            age=29,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Team Member & Pending Freelancer
        self.team_user = User.objects.create_user(
            username='offer_team',
            email='offer_team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(
            user=self.team_user,
            phone_number='03037778899',
        )
        WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat_plumbing,
            cnic='35202-1010101-5',
            age=32,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

        self.pending_user = User.objects.create_user(
            username='offer_pending',
            email='offer_pending@quickhire.pk',
            password=self.password,
        )
        pending_cp = ClientProfile.objects.create(
            user=self.pending_user,
            phone_number='03038889900',
        )
        WorkerBio.objects.create(
            client_profile=pending_cp,
            category=self.cat_plumbing,
            cnic='35202-2020202-6',
            age=24,
            city='Lahore',
            worker_type='freelancer',
            verification_status='pending',
            is_verified=False,
        )

        self.open_req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            tier='freelancer',
            description='Replace bathroom mixer',
            city='Lahore',
            area='Gulberg',
            address='House 12, Street 4',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(15, 0),
            payment_method='cash',
            offered_price=Decimal('1200.00'),
            status='open_for_bids',
        )
        self.offers_url = f'/hiring/requests/{self.open_req.id}/offers/'

    def test_freelancer_can_submit_counter_offer(self):
        self.client.force_authenticate(user=self.free1_user)
        res = self.client.post(
            self.offers_url,
            {'proposed_price': '1450.00', 'message': '  Can arrive in 30 mins  '},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['proposed_price'], '1450.00')
        self.assertEqual(res.data['message'], 'Can arrive in 30 mins')
        self.assertEqual(res.data['status'], 'pending')
        self.assertEqual(res.data['worker_rating'], '4.75')
        self.assertEqual(res.data['worker_experience'], 6)
        self.assertEqual(Offer.objects.filter(service_request=self.open_req).count(), 1)

    def test_freelancer_omitting_price_accepts_client_offered_price(self):
        self.client.force_authenticate(user=self.free1_user)
        res = self.client.post(
            self.offers_url,
            {'message': 'Agreed with your fare'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['proposed_price'], '1200.00')
        self.assertEqual(res.data['status'], 'pending')

    def test_duplicate_pending_offer_rejected_but_allowed_after_withdrawn(self):
        self.client.force_authenticate(user=self.free1_user)
        r1 = self.client.post(self.offers_url, {'proposed_price': '1300.00'}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)

        r_dup = self.client.post(self.offers_url, {'proposed_price': '1250.00'}, format='json')
        self.assertEqual(r_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Withdraw the first offer -> new pending offer should succeed
        Offer.objects.filter(pk=r1.data['id']).update(status='withdrawn')
        r2 = self.client.post(self.offers_url, {'proposed_price': '1250.00'}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)

    def test_offer_rejected_for_wrong_city_wrong_category_self_request_or_closed_status(self):
        # Wrong city
        self.client.force_authenticate(user=self.karachi_user)
        self.assertEqual(
            self.client.post(self.offers_url, {'proposed_price': '1200.00'}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Wrong category
        self.client.force_authenticate(user=self.ac_user)
        self.assertEqual(
            self.client.post(self.offers_url, {'proposed_price': '1200.00'}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Self request
        own_req = ServiceRequest.objects.create(
            client=self.free1_cp,
            category=self.cat_plumbing,
            tier='freelancer',
            description='My own tap',
            city='Lahore',
            area='Gulberg',
            address='House 1',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(16, 0),
            payment_method='cash',
            offered_price=Decimal('1000.00'),
            status='open_for_bids',
        )
        self.client.force_authenticate(user=self.free1_user)
        self.assertEqual(
            self.client.post(
                f'/hiring/requests/{own_req.id}/offers/',
                {'proposed_price': '1000.00'},
                format='json',
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Closed statuses
        for bad_status in ['waiting_client_fallback', 'assigned', 'cancelled']:
            self.open_req.status = bad_status
            self.open_req.save(update_fields=['status'])
            self.assertEqual(
                self.client.post(
                    self.offers_url,
                    {'proposed_price': '1200.00'},
                    format='json',
                ).status_code,
                status.HTTP_400_BAD_REQUEST,
            )

    def test_post_offer_access_control(self):
        self.assertEqual(
            self.client.post(self.offers_url, {'proposed_price': '1200.00'}, format='json').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for user in [self.team_user, self.pending_user, self.client_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(
                self.client.post(
                    self.offers_url,
                    {'proposed_price': '1200.00'},
                    format='json',
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_invalid_proposed_price_rejected(self):
        self.client.force_authenticate(user=self.free1_user)
        res = self.client.post(self.offers_url, {'proposed_price': '0.00'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('proposed_price', res.data)

    def test_client_lists_anonymous_offers_with_strict_masking(self):
        Offer.objects.create(
            service_request=self.open_req,
            worker=self.free1_bio,
            proposed_price=Decimal('1350.00'),
            message='Experienced plumber',
            status='pending',
        )
        Offer.objects.create(
            service_request=self.open_req,
            worker=self.free2_bio,
            proposed_price=Decimal('1200.00'),
            message='Available now',
            status='pending',
        )

        self.client.force_authenticate(user=self.client_user)
        res = self.client.get(self.offers_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 2)

        first = res.data[0]
        self.assertEqual(first['proposed_price'], '1350.00')
        self.assertEqual(first['worker_rating'], '4.75')
        self.assertEqual(first['worker_experience'], 6)

        for forbidden_key in ['worker', 'worker_name', 'phone_number', 'cnic', 'email', 'worker_photo']:
            self.assertNotIn(forbidden_key, first)

        raw = str(res.data)
        self.assertNotIn('Kamran', raw)
        self.assertNotIn('Salman', raw)
        self.assertNotIn('03033334455', raw)
        self.assertNotIn('35202-6161616-1', raw)
        self.assertNotIn('offer_free1@quickhire.pk', raw)

    def test_get_offers_access_control(self):
        self.assertEqual(self.client.get(self.offers_url).status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.other_client_user, self.free1_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.offers_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_nonexistent_request_returns_404_and_delete_returns_405(self):
        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(
            self.client.get('/hiring/requests/999999/offers/').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(self.offers_url).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )


class ServiceRequestOfferAcceptTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-accept',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='acc_client',
            email='acc_client@quickhire.pk',
            first_name='Hamza',
            last_name='Butt',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03041112233',
        )

        self.other_client_user = User.objects.create_user(
            username='acc_other',
            email='acc_other@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.other_client_user,
            phone_number='03042223344',
        )

        self.free1_user = User.objects.create_user(
            username='acc_free1',
            email='acc_free1@quickhire.pk',
            first_name='Asif',
            last_name='Ali',
            password=self.password,
        )
        free1_cp = ClientProfile.objects.create(
            user=self.free1_user,
            phone_number='03043334455',
        )
        self.free1_bio = WorkerBio.objects.create(
            client_profile=free1_cp,
            category=self.cat_plumbing,
            cnic='35202-3131313-1',
            age=29,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
            average_rating=Decimal('4.60'),
        )

        self.free2_user = User.objects.create_user(
            username='acc_free2',
            email='acc_free2@quickhire.pk',
            password=self.password,
        )
        free2_cp = ClientProfile.objects.create(
            user=self.free2_user,
            phone_number='03044445566',
        )
        self.free2_bio = WorkerBio.objects.create(
            client_profile=free2_cp,
            category=self.cat_plumbing,
            cnic='35202-4141414-2',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.free3_user = User.objects.create_user(
            username='acc_free3',
            email='acc_free3@quickhire.pk',
            password=self.password,
        )
        free3_cp = ClientProfile.objects.create(
            user=self.free3_user,
            phone_number='03045556677',
        )
        self.free3_bio = WorkerBio.objects.create(
            client_profile=free3_cp,
            category=self.cat_plumbing,
            cnic='35202-5151515-3',
            age=31,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            tier='freelancer',
            description='Fix bathroom geyser pipe',
            city='Lahore',
            area='Model Town',
            address='House 14, Block G',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(12, 0),
            payment_method='cash',
            offered_price=Decimal('1400.00'),
            status='open_for_bids',
            timeout_alert_at=timezone.now() + timedelta(minutes=15),
        )

        self.offer1 = Offer.objects.create(
            service_request=self.req,
            worker=self.free1_bio,
            proposed_price=Decimal('1350.00'),
            message='Ready right now',
            status='pending',
        )
        self.offer2 = Offer.objects.create(
            service_request=self.req,
            worker=self.free2_bio,
            proposed_price=Decimal('1500.00'),
            status='pending',
        )
        self.offer3_withdrawn = Offer.objects.create(
            service_request=self.req,
            worker=self.free3_bio,
            proposed_price=Decimal('1600.00'),
            status='withdrawn',
        )
        self.accept_url = f'/hiring/requests/{self.req.id}/offers/{self.offer1.id}/accept/'

    def test_client_accepts_offer_atomically_assigns_worker_and_rejects_other_pending_offers(self):
        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.accept_url, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'assigned')
        self.assertEqual(res.data['assigned_worker'], self.free1_bio.id)
        self.assertEqual(res.data['worker_name'], 'Asif Ali')
        self.assertEqual(res.data['agreed_price'], '1350.00')
        self.assertIsNotNone(res.data['assigned_at'])
        self.assertIsNone(res.data['timeout_alert_at'])

        # Contact masking check
        raw = str(res.data)
        self.assertNotIn('03043334455', raw)
        self.assertNotIn('35202-3131313-1', raw)
        self.assertNotIn('phone_number', res.data)

        self.req.refresh_from_db()
        self.offer1.refresh_from_db()
        self.offer2.refresh_from_db()
        self.offer3_withdrawn.refresh_from_db()

        self.assertEqual(self.req.status, 'assigned')
        self.assertEqual(self.req.assigned_worker_id, self.free1_bio.id)
        self.assertIsNone(self.req.assigned_by)
        self.assertEqual(self.req.agreed_price, Decimal('1350.00'))
        self.assertIsNone(self.req.timeout_alert_at)

        self.assertEqual(self.offer1.status, 'accepted')
        self.assertEqual(self.offer2.status, 'rejected')
        self.assertEqual(self.offer3_withdrawn.status, 'withdrawn')

    def test_accept_rejected_when_request_not_open_or_offer_not_pending(self):
        self.client.force_authenticate(user=self.client_user)

        # Cannot accept a withdrawn offer
        res_withdrawn = self.client.post(
            f'/hiring/requests/{self.req.id}/offers/{self.offer3_withdrawn.id}/accept/',
            format='json',
        )
        self.assertEqual(res_withdrawn.status_code, status.HTTP_400_BAD_REQUEST)

        # Accept valid offer1 once, then second attempt must fail
        self.assertEqual(self.client.post(self.accept_url, format='json').status_code, status.HTTP_200_OK)
        res_again = self.client.post(self.accept_url, format='json')
        self.assertEqual(res_again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_accept_rejected_if_worker_no_longer_verified(self):
        self.free1_bio.is_verified = False
        self.free1_bio.verification_status = 'rejected'
        self.free1_bio.save(update_fields=['is_verified', 'verification_status'])

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.accept_url, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_offer_from_different_request_returns_404(self):
        other_req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            tier='freelancer',
            description='Another job',
            city='Lahore',
            area='DHA',
            address='House 99',
            scheduled_date=self.today + timedelta(days=1),
            scheduled_time=time(13, 0),
            payment_method='cash',
            offered_price=Decimal('1200.00'),
            status='open_for_bids',
        )
        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(
            f'/hiring/requests/{other_req.id}/offers/{self.offer1.id}/accept/',
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_non_owner_freelancer_and_unauthenticated_rejected(self):
        self.assertEqual(
            self.client.post(self.accept_url, format='json').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for user in [self.other_client_user, self.free1_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(
                self.client.post(self.accept_url, format='json').status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_get_method_not_allowed(self):
        self.client.force_authenticate(user=self.client_user)
        res = self.client.get(self.accept_url)
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ServiceRequestLifecycleTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-lifecycle',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='lc_client',
            email='lc_client@quickhire.pk',
            first_name='Tariq',
            last_name='Mehmood',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03051112233',
        )

        # Freelancer Worker
        self.free_user = User.objects.create_user(
            username='lc_free',
            email='lc_free@quickhire.pk',
            password=self.password,
        )
        free_cp = ClientProfile.objects.create(user=self.free_user, phone_number='03052223344')
        self.free_bio = WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat_ac,
            cnic='35202-1313131-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Team Worker
        self.team_user = User.objects.create_user(
            username='lc_team',
            email='lc_team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(user=self.team_user, phone_number='03053334455')
        self.team_bio = WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat_ac,
            cnic='35202-1414141-2',
            age=31,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

        # Unassigned Other Worker
        self.other_worker_user = User.objects.create_user(
            username='lc_other_w',
            email='lc_other_w@quickhire.pk',
            password=self.password,
        )
        other_w_cp = ClientProfile.objects.create(
            user=self.other_worker_user,
            phone_number='03054445566',
        )
        WorkerBio.objects.create(
            client_profile=other_w_cp,
            category=self.cat_ac,
            cnic='35202-1515151-3',
            age=26,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

    def _make_req(self, *, worker, tier='freelancer', status_val='assigned', price='1500.00', method='cash'):
        return ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_ac,
            assigned_worker=worker,
            tier=tier,
            description='AC gas refill',
            city='Lahore',
            area='DHA',
            address='House 10, Street 2',
            scheduled_date=self.today,
            scheduled_time=time(14, 0),
            payment_method=method,
            agreed_price=Decimal(price),
            status=status_val,
        )

    def test_assigned_worker_can_start_request(self):
        req = self._make_req(worker=self.free_bio, status_val='assigned')
        self.client.force_authenticate(user=self.free_user)
        res = self.client.post(f'/hiring/requests/{req.id}/start/', format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'in_progress')

        req.refresh_from_db()
        self.assertEqual(req.status, 'in_progress')

    def test_start_rejected_for_invalid_status_or_non_assigned_user(self):
        req = self._make_req(worker=self.free_bio, status_val='in_progress')
        url = f'/hiring/requests/{req.id}/start/'

        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.client_user, self.other_worker_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_complete_freelancer_request_creates_15_percent_commission_payment(self):
        req = self._make_req(
            worker=self.free_bio,
            tier='freelancer',
            status_val='in_progress',
            price='1500.00',
            method='cash',
        )
        self.client.force_authenticate(user=self.free_user)
        res = self.client.post(f'/hiring/requests/{req.id}/complete/', format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'completed')
        self.assertIsNotNone(res.data['completed_at'])
        self.assertIn('payment_id', res.data)

        payment = Payment.objects.get(service_request=req)
        self.assertEqual(res.data['payment_id'], payment.id)
        self.assertEqual(payment.amount, Decimal('1500.00'))
        self.assertEqual(payment.commission_rate, Decimal('15.00'))
        self.assertEqual(payment.commission_amount, Decimal('225.00'))
        self.assertEqual(payment.worker_earning, Decimal('1275.00'))
        self.assertEqual(payment.method, 'cash')
        self.assertEqual(payment.status, 'pending')

    def test_complete_team_request_creates_zero_commission_payment(self):
        req = self._make_req(
            worker=self.team_bio,
            tier='pro',
            status_val='in_progress',
            price='2500.00',
            method='online',
        )
        self.client.force_authenticate(user=self.team_user)
        res = self.client.post(f'/hiring/requests/{req.id}/complete/', format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'completed')

        payment = Payment.objects.get(service_request=req)
        self.assertEqual(payment.amount, Decimal('2500.00'))
        self.assertEqual(payment.commission_rate, Decimal('0.00'))
        self.assertEqual(payment.commission_amount, Decimal('0.00'))
        self.assertEqual(payment.worker_earning, Decimal('0.00'))
        self.assertEqual(payment.method, 'online')
        self.assertEqual(payment.status, 'pending')

    def test_complete_rejected_when_not_in_progress(self):
        self.client.force_authenticate(user=self.free_user)
        for bad_status in ['assigned', 'completed', 'cancelled']:
            req = self._make_req(worker=self.free_bio, status_val=bad_status)
            res = self.client.post(f'/hiring/requests/{req.id}/complete/', format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertFalse(Payment.objects.filter(service_request=req).exists())

    def test_complete_access_control_and_method_guard(self):
        req = self._make_req(worker=self.free_bio, status_val='in_progress')
        url = f'/hiring/requests/{req.id}/complete/'

        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.client_user, self.other_worker_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ServiceRequestReviewTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_paint = ServiceCategory.objects.create(
            name='Painting',
            slug='painting-review',
            pro_fixed_price=Decimal('3000.00'),
            price_unit='flat',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='rev_client',
            email='rev_client@quickhire.pk',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03061112233',
        )

        self.other_client_user = User.objects.create_user(
            username='rev_other',
            email='rev_other@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.other_client_user,
            phone_number='03062223344',
        )

        self.worker_user = User.objects.create_user(
            username='rev_worker',
            email='rev_worker@quickhire.pk',
            password=self.password,
        )
        worker_cp = ClientProfile.objects.create(
            user=self.worker_user,
            phone_number='03063334455',
        )
        self.worker_bio = WorkerBio.objects.create(
            client_profile=worker_cp,
            category=self.cat_paint,
            cnic='35202-1616161-1',
            age=30,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

    def _make_completed_request(self, *, status_val='completed', payment_status='paid'):
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_paint,
            assigned_worker=self.worker_bio,
            tier='freelancer',
            description='Paint bedroom wall',
            city='Lahore',
            area='Bahria Town',
            address='House 88, Sector C',
            scheduled_date=self.today,
            scheduled_time=time(10, 0),
            payment_method='cash',
            agreed_price=Decimal('3000.00'),
            status=status_val,
        )
        if payment_status is not None:
            Payment.objects.create(
                service_request=req,
                amount=Decimal('3000.00'),
                commission_rate=Decimal('15.00'),
                commission_amount=Decimal('450.00'),
                worker_earning=Decimal('2550.00'),
                method='cash',
                status=payment_status,
            )
        return req

    def test_client_submits_review_and_recalculates_worker_average_rating(self):
        req1 = self._make_completed_request()
        req2 = self._make_completed_request()

        self.client.force_authenticate(user=self.client_user)
        r1 = self.client.post(
            f'/hiring/requests/{req1.id}/review/',
            {'rating': 5, 'comment': '  Excellent work!  '},
            format='json',
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r1.data['rating'], 5)
        self.assertEqual(r1.data['comment'], 'Excellent work!')
        self.worker_bio.refresh_from_db()
        self.assertEqual(self.worker_bio.average_rating, Decimal('5.00'))

        r2 = self.client.post(
            f'/hiring/requests/{req2.id}/review/',
            {'rating': 4},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.worker_bio.refresh_from_db()
        self.assertEqual(self.worker_bio.average_rating, Decimal('4.50'))
        self.assertEqual(Review.objects.filter(worker=self.worker_bio).count(), 2)

    def test_review_rejected_if_request_not_completed(self):
        self.client.force_authenticate(user=self.client_user)
        for bad_status in ['assigned', 'in_progress']:
            req = self._make_completed_request(status_val=bad_status, payment_status='paid')
            res = self.client.post(
                f'/hiring/requests/{req.id}/review/',
                {'rating': 5},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_review_rejected_if_payment_missing_or_unpaid(self):
        self.client.force_authenticate(user=self.client_user)
        for pay_status in [None, 'pending', 'disputed']:
            req = self._make_completed_request(status_val='completed', payment_status=pay_status)
            res = self.client.post(
                f'/hiring/requests/{req.id}/review/',
                {'rating': 5},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_review_rejected(self):
        req = self._make_completed_request()
        url = f'/hiring/requests/{req.id}/review/'
        self.client.force_authenticate(user=self.client_user)

        self.assertEqual(
            self.client.post(url, {'rating': 5}, format='json').status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            self.client.post(url, {'rating': 4}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_invalid_rating_out_of_range_rejected(self):
        req = self._make_completed_request()
        url = f'/hiring/requests/{req.id}/review/'
        self.client.force_authenticate(user=self.client_user)

        for payload in [{}, {'rating': 0}, {'rating': 6}]:
            res = self.client.post(url, payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('rating', res.data)

    def test_review_access_control_and_method_guard(self):
        req = self._make_completed_request()
        url = f'/hiring/requests/{req.id}/review/'

        self.assertEqual(
            self.client.post(url, {'rating': 5}, format='json').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for user in [self.worker_user, self.other_client_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(
                self.client.post(url, {'rating': 5}, format='json').status_code,
                status.HTTP_403_FORBIDDEN,
            )

        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class HiringAuditFixesTests(APITestCase):
    """Tests for double-booking guard, scheduled_date workload, phone leak rejection, and normalize_city."""

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-fixes',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='fix_client',
            email='fix_client@quickhire.pk',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03071112233',
        )

        # Team Member 1
        self.team1_user = User.objects.create_user(
            username='fix_team1',
            email='fix_team1@quickhire.pk',
            password=self.password,
        )
        team1_cp = ClientProfile.objects.create(user=self.team1_user, phone_number='03072223344')
        self.team1_bio = WorkerBio.objects.create(
            client_profile=team1_cp,
            category=self.cat_plumbing,
            cnic='35202-1717171-1',
            age=29,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            is_available=True,
        )

        # Team Member 2
        self.team2_user = User.objects.create_user(
            username='fix_team2',
            email='fix_team2@quickhire.pk',
            password=self.password,
        )
        team2_cp = ClientProfile.objects.create(user=self.team2_user, phone_number='03073334455')
        self.team2_bio = WorkerBio.objects.create(
            client_profile=team2_cp,
            category=self.cat_plumbing,
            cnic='35202-1818181-2',
            age=31,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            is_available=True,
        )

        # Freelancer
        self.free_user = User.objects.create_user(
            username='fix_free',
            email='fix_free@quickhire.pk',
            password=self.password,
        )
        free_cp = ClientProfile.objects.create(user=self.free_user, phone_number='03074445566')
        self.free_bio = WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat_plumbing,
            cnic='35202-1919191-3',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.base_pro_payload = {
            'category': self.cat_plumbing.id,
            'tier': 'pro',
            'description': 'Fix kitchen pipe leak, estimate around Rs 1500',
            'city': '  lahore ',
            'area': 'DHA Phase 5, Sector K',
            'address': 'House 123-B, Street 45, Block 6',
            'scheduled_date': str(self.tomorrow),
            'scheduled_time': '14:00:00',
            'payment_method': 'cash',
        }

    def _assign_job(self, worker, *, sched_date, sched_time, status_val='assigned'):
        return ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            assigned_worker=worker,
            tier='pro',
            description='Existing job',
            city='Lahore',
            area='Gulberg',
            address='House 1',
            scheduled_date=sched_date,
            scheduled_time=sched_time,
            payment_method='cash',
            agreed_price=Decimal('1500.00'),
            status=status_val,
        )

    def test_double_booking_skips_worker_busy_within_2_hours_and_falls_back_when_all_busy(self):
        # team1 has an 'assigned' job at 12:30 (1.5h before 14:00 -> busy)
        self._assign_job(
            self.team1_bio,
            sched_date=self.tomorrow,
            sched_time=time(12, 30),
            status_val='assigned',
        )

        self.client.force_authenticate(user=self.client_user)
        res1 = self.client.post('/hiring/requests/', self.base_pro_payload, format='json')
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res1.data['status'], 'assigned')
        self.assertEqual(res1.data['assigned_worker'], self.team2_bio.id)

        # Now team2 is busy at 14:00 too; another request at 15:30 (within 2h of 14:00
        # AND within 3h of 12:30, so team1 is free at 15:30 -> gets team1!).
        # Instead test 14:30: team1 busy (12:30 + 2h = 14:30 inclusive) & team2 busy (14:00) -> fallback!
        res2 = self.client.post(
            '/hiring/requests/',
            {**self.base_pro_payload, 'scheduled_time': '14:30:00'},
            format='json',
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data['status'], 'waiting_client_fallback')
        self.assertIsNone(res2.data['assigned_worker'])

    def test_in_progress_blocks_within_2h_but_completed_or_outside_2h_does_not(self):
        # team1 has a 'completed' job at 14:00 (NOT busy)
        self._assign_job(
            self.team1_bio,
            sched_date=self.tomorrow,
            sched_time=time(14, 0),
            status_val='completed',
        )
        # team2 has an 'in_progress' job at 15:00 (within 2h -> busy)
        self._assign_job(
            self.team2_bio,
            sched_date=self.tomorrow,
            sched_time=time(15, 0),
            status_val='in_progress',
        )

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post('/hiring/requests/', self.base_pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'assigned')
        self.assertEqual(res.data['assigned_worker'], self.team1_bio.id)

        # New request at 17:01 (> 2h after team2's 15:00) -> team2 is free and has fewer/equal jobs
        res_outside = self.client.post(
            '/hiring/requests/',
            {**self.base_pro_payload, 'scheduled_time': '17:01:00'},
            format='json',
        )
        self.assertEqual(res_outside.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_outside.data['status'], 'assigned')
        self.assertEqual(res_outside.data['assigned_worker'], self.team2_bio.id)

    def test_workload_counted_on_scheduled_date_not_today(self):
        # Give team1 TWO jobs today, ZERO jobs tomorrow
        self._assign_job(self.team1_bio, sched_date=self.today, sched_time=time(9, 0))
        self._assign_job(self.team1_bio, sched_date=self.today, sched_time=time(13, 0))
        # Give team2 ZERO jobs today, ONE job tomorrow (outside 2h window)
        self._assign_job(self.team2_bio, sched_date=self.tomorrow, sched_time=time(9, 0))

        self.client.force_authenticate(user=self.client_user)
        res = self.client.post('/hiring/requests/', self.base_pro_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['status'], 'assigned')
        # team1 has 0 jobs tomorrow vs team2's 1 job tomorrow -> must pick team1!
        self.assertEqual(res.data['assigned_worker'], self.team1_bio.id)

    def test_phone_numbers_rejected_in_request_fields_and_offer_message(self):
        self.client.force_authenticate(user=self.client_user)
        phone_samples = [
            'Call me at 03001234567',
            'Reach 0300-1234567',
            'WhatsApp 0300 1234567 please',
            'Contact +92 300 1234567 asap',
            'Number 0092-321-9876543',
        ]
        for field in ['description', 'area', 'address']:
            for sample in phone_samples:
                payload = {**self.base_pro_payload, field: sample}
                res = self.client.post('/hiring/requests/', payload, format='json')
                self.assertEqual(
                    res.status_code,
                    status.HTTP_400_BAD_REQUEST,
                    f"Expected 400 for {field}={sample!r}",
                )
                self.assertIn(field, res.data)

        # Create a valid open freelancer request, then reject phone in offer message
        open_res = self.client.post(
            '/hiring/requests/',
            {**self.base_pro_payload, 'tier': 'freelancer', 'offered_price': '1200.00'},
            format='json',
        )
        self.assertEqual(open_res.status_code, status.HTTP_201_CREATED)
        offer_url = f"/hiring/requests/{open_res.data['id']}/offers/"

        self.client.force_authenticate(user=self.free_user)
        for sample in phone_samples:
            res = self.client.post(
                offer_url,
                {'proposed_price': '1300.00', 'message': sample},
                format='json',
            )
            self.assertEqual(
                res.status_code,
                status.HTTP_400_BAD_REQUEST,
                f"Expected 400 for offer message={sample!r}",
            )
            self.assertIn('message', res.data)

    def test_normal_prices_house_numbers_and_dates_accepted(self):
        self.client.force_authenticate(user=self.client_user)
        payload = {
            **self.base_pro_payload,
            'tier': 'freelancer',
            'offered_price': '2500.00',
            'description': 'Need repair on 2026-12-28, budget Rs 2500 - 3000 for 2 units',
            'area': 'Phase 5, Sector 12-A',
            'address': 'House 300-A, Street 12, Plot 1045, Zip 54000',
        }
        res = self.client.post('/hiring/requests/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.free_user)
        offer_res = self.client.post(
            f"/hiring/requests/{res.data['id']}/offers/",
            {
                'proposed_price': '2750.00',
                'message': 'Will arrive on 28/12/2026 at 14:30, charges Rs 2750',
            },
            format='json',
        )
        self.assertEqual(offer_res.status_code, status.HTTP_201_CREATED)

    def test_normalize_city_accepts_allowed_cities_and_rejects_others(self):
        from worker.utils import normalize_city

        for raw, expected in [
            ('  karachi ', 'Karachi'),
            ('LAHORE', 'Lahore'),
            ('Islamabad', 'Islamabad'),
            (' rawalpindi', 'Rawalpindi'),
            ('FAISALABAD ', 'Faisalabad'),
            ('multan', 'Multan'),
            ('Peshawar', 'Peshawar'),
            (' quetta ', 'Quetta'),
        ]:
            self.assertEqual(normalize_city(raw), expected)

        for invalid in ['', '   ', 'Sialkot', 'Hyderabad', 'London']:
            with self.assertRaises(ValueError):
                normalize_city(invalid)
