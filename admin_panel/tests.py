from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Client.models import ClientProfile
from finance.models import Payment, Payout, WorkerDue
from hiring.models import Offer, ServiceRequest
from worker.models import WorkerBio
from .models import ServiceCategory
from .permissions import GROUP_DISPATCHER, GROUP_FINANCE, GROUP_SUPER_ADMIN


class AdminCategoryListCreateTests(APITestCase):
    url = '/admin-panel/categories/'

    def setUp(self):
        self.password = 'Str0ngPass!99'

        self.g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        self.g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        self.g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='sa_user',
            email='sa@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.super_admin.groups.add(self.g_super)

        self.superuser = User.objects.create_superuser(
            username='root_admin',
            email='root@quickhire.pk',
            password=self.password,
        )

        self.dispatcher = User.objects.create_user(
            username='disp_user',
            email='disp@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.dispatcher.groups.add(self.g_disp)

        self.finance_admin = User.objects.create_user(
            username='fin_user',
            email='fin@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.finance_admin.groups.add(self.g_fin)

        self.plain_client = User.objects.create_user(
            username='plain_client',
            email='plain@quickhire.pk',
            password=self.password,
        )

        self.non_staff_in_group = User.objects.create_user(
            username='non_staff_sa',
            email='nssa@quickhire.pk',
            password=self.password,
            is_staff=False,
        )
        self.non_staff_in_group.groups.add(self.g_super)

        self.cat_active = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_inactive = ServiceCategory.objects.create(
            name='Legacy Carpentry',
            slug='legacy-carpentry',
            pro_fixed_price=Decimal('2000.00'),
            price_unit='flat',
            is_active=False,
        )

    def test_super_admin_and_superuser_can_create_category_with_auto_or_custom_slug(self):
        self.client.force_authenticate(user=self.super_admin)
        r1 = self.client.post(
            self.url,
            {
                'name': '  AC Repair  ',
                'description': '  Split and window AC service  ',
                'pro_fixed_price': '2500.00',
                'price_unit': 'flat',
            },
            format='json',
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r1.data['name'], 'AC Repair')
        self.assertEqual(r1.data['slug'], 'ac-repair')
        self.assertEqual(r1.data['description'], 'Split and window AC service')
        self.assertEqual(r1.data['pro_fixed_price'], '2500.00')
        self.assertTrue(r1.data['is_active'])

        self.client.force_authenticate(user=self.superuser)
        r2 = self.client.post(
            self.url,
            {
                'name': 'Home Cleaning',
                'slug': 'deep-cleaning',
                'pro_fixed_price': '1800.00',
                'price_unit': 'day',
                'is_active': False,
            },
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.data['slug'], 'deep-cleaning')
        self.assertFalse(r2.data['is_active'])

    def test_super_admin_lists_all_categories_including_inactive_and_filters(self):
        self.client.force_authenticate(user=self.super_admin)

        r_all = self.client.get(self.url)
        self.assertEqual(r_all.status_code, status.HTTP_200_OK)
        self.assertEqual({c['id'] for c in r_all.data}, {self.cat_active.id, self.cat_inactive.id})

        r_true = self.client.get(f'{self.url}?is_active=true')
        self.assertEqual([c['id'] for c in r_true.data], [self.cat_active.id])

        r_false = self.client.get(f'{self.url}?is_active=false')
        self.assertEqual([c['id'] for c in r_false.data], [self.cat_inactive.id])

    def test_duplicate_name_duplicate_slug_and_invalid_price_rejected(self):
        self.client.force_authenticate(user=self.super_admin)

        # Case-insensitive duplicate name
        r_dup_name = self.client.post(
            self.url,
            {'name': 'plumbing', 'pro_fixed_price': '1000.00', 'price_unit': 'flat'},
            format='json',
        )
        self.assertEqual(r_dup_name.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', r_dup_name.data)

        # Duplicate slug
        r_dup_slug = self.client.post(
            self.url,
            {'name': 'Pipe Fixing', 'slug': 'plumbing', 'pro_fixed_price': '1000.00', 'price_unit': 'flat'},
            format='json',
        )
        self.assertEqual(r_dup_slug.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('slug', r_dup_slug.data)

        # Non-positive price
        r_bad_price = self.client.post(
            self.url,
            {'name': 'Painting', 'pro_fixed_price': '0.00', 'price_unit': 'flat'},
            format='json',
        )
        self.assertEqual(r_bad_price.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('pro_fixed_price', r_bad_price.data)

        # Invalid price unit
        r_bad_unit = self.client.post(
            self.url,
            {'name': 'Painting', 'pro_fixed_price': '1000.00', 'price_unit': 'year'},
            format='json',
        )
        self.assertEqual(r_bad_unit.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('price_unit', r_bad_unit.data)

    def test_dispatcher_finance_client_and_non_staff_rejected(self):
        for user in [self.dispatcher, self.finance_admin, self.plain_client, self.non_staff_in_group]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(
                self.client.post(
                    self.url,
                    {'name': 'Electrician', 'pro_fixed_price': '1200.00', 'price_unit': 'flat'},
                    format='json',
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_unauthenticated_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_delete_method_not_allowed_on_collection(self):
        self.client.force_authenticate(user=self.super_admin)
        self.assertEqual(self.client.delete(self.url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class AdminCategoryDetailTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'

        g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='det_sa',
            email='det_sa@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.super_admin.groups.add(g_super)

        self.dispatcher = User.objects.create_user(
            username='det_disp',
            email='det_disp@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.dispatcher.groups.add(g_disp)

        self.finance_admin = User.objects.create_user(
            username='det_fin',
            email='det_fin@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.finance_admin.groups.add(g_fin)

        self.plain_client = User.objects.create_user(
            username='det_client',
            email='det_client@quickhire.pk',
            password=self.password,
        )

        self.cat1 = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat2 = ServiceCategory.objects.create(
            name='Electrician',
            slug='electrician',
            pro_fixed_price=Decimal('1800.00'),
            price_unit='flat',
            is_active=True,
        )
        self.url1 = f'/admin-panel/categories/{self.cat1.id}/'

    def test_super_admin_can_retrieve_and_patch_category(self):
        self.client.force_authenticate(user=self.super_admin)

        r_get = self.client.get(self.url1)
        self.assertEqual(r_get.status_code, status.HTTP_200_OK)
        self.assertEqual(r_get.data['name'], 'Plumbing')

        r_patch = self.client.patch(
            self.url1,
            {
                'name': 'Plumbing',
                'slug': 'plumbing',
                'pro_fixed_price': '1750.00',
                'is_active': False,
            },
            format='json',
        )
        self.assertEqual(r_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(r_patch.data['pro_fixed_price'], '1750.00')
        self.assertFalse(r_patch.data['is_active'])

        self.cat1.refresh_from_db()
        self.assertEqual(self.cat1.pro_fixed_price, Decimal('1750.00'))
        self.assertFalse(self.cat1.is_active)

    def test_patch_rejects_duplicate_name_duplicate_slug_and_invalid_price(self):
        self.client.force_authenticate(user=self.super_admin)

        r_dup_name = self.client.patch(self.url1, {'name': 'electrician'}, format='json')
        self.assertEqual(r_dup_name.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', r_dup_name.data)

        r_dup_slug = self.client.patch(self.url1, {'slug': 'electrician'}, format='json')
        self.assertEqual(r_dup_slug.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('slug', r_dup_slug.data)

        r_blank_slug = self.client.patch(self.url1, {'slug': '   '}, format='json')
        self.assertEqual(r_blank_slug.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('slug', r_blank_slug.data)

        r_bad_price = self.client.patch(self.url1, {'pro_fixed_price': '-50.00'}, format='json')
        self.assertEqual(r_bad_price.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('pro_fixed_price', r_bad_price.data)

    def test_delete_unused_category_succeeds(self):
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.delete(self.url1)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(ServiceCategory.objects.filter(pk=self.cat1.id).exists())

    def test_delete_protected_category_returns_400_instead_of_500(self):
        worker_user = User.objects.create_user(
            username='cat_worker',
            email='cat_worker@quickhire.pk',
            password=self.password,
        )
        cp = ClientProfile.objects.create(user=worker_user, phone_number='03151112233')
        WorkerBio.objects.create(
            client_profile=cp,
            category=self.cat1,
            cnic='35202-6262621-1',
            age=28,
            city='Lahore',
        )

        self.client.force_authenticate(user=self.super_admin)
        res = self.client.delete(self.url1)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(ServiceCategory.objects.filter(pk=self.cat1.id).exists())

    def test_non_super_admin_and_unauthenticated_rejected(self):
        self.assertEqual(self.client.get(self.url1).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.patch(self.url1, {}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.delete(self.url1).status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.dispatcher, self.finance_admin, self.plain_client]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.url1).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.patch(self.url1, {'is_active': False}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.delete(self.url1).status_code, status.HTTP_403_FORBIDDEN)

    def test_put_method_not_allowed_and_missing_returns_404(self):
        self.client.force_authenticate(user=self.super_admin)
        self.assertEqual(self.client.put(self.url1, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get('/admin-panel/categories/999999/').status_code, status.HTTP_404_NOT_FOUND)


class AdminWorkerVerificationTests(APITestCase):
    pending_url = '/admin-panel/workers/pending/'

    def setUp(self):
        self.password = 'Str0ngPass!99'

        g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='wv_sa',
            email='wv_sa@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.super_admin.groups.add(g_super)

        self.dispatcher = User.objects.create_user(
            username='wv_disp',
            email='wv_disp@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.dispatcher.groups.add(g_disp)

        self.finance_admin = User.objects.create_user(
            username='wv_fin',
            email='wv_fin@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.finance_admin.groups.add(g_fin)

        self.plain_client = User.objects.create_user(
            username='wv_client',
            email='wv_client@quickhire.pk',
            password=self.password,
        )

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-wv',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-wv',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )
        self.cat_inactive = ServiceCategory.objects.create(
            name='Old Service',
            slug='old-wv',
            pro_fixed_price=Decimal('1000.00'),
            price_unit='flat',
            is_active=False,
        )

        self.w_pending_lhr = self._make_worker(
            username='w_pend_1',
            phone='03161112233',
            cnic='35202-7171711-1',
            city='Lahore',
            category=self.cat_plumbing,
            verification_status='pending',
        )
        self.w_pending_khi = self._make_worker(
            username='w_pend_2',
            phone='03162223344',
            cnic='35202-7171712-2',
            city='Karachi',
            category=self.cat_ac,
            verification_status='pending',
        )
        self.w_approved = self._make_worker(
            username='w_appr_1',
            phone='03163334455',
            cnic='35202-7171713-3',
            city='Lahore',
            category=self.cat_plumbing,
            verification_status='approved',
            is_verified=True,
        )
        self.w_rejected = self._make_worker(
            username='w_rej_1',
            phone='03164445566',
            cnic='35202-7171714-4',
            city='Lahore',
            category=self.cat_plumbing,
            verification_status='rejected',
        )

    def _make_worker(
        self,
        *,
        username,
        phone,
        cnic,
        city,
        category,
        verification_status='pending',
        is_verified=False,
    ):
        u = User.objects.create_user(
            username=username,
            email=f'{username}@quickhire.pk',
            first_name='Worker',
            last_name=username,
            password=self.password,
        )
        cp = ClientProfile.objects.create(user=u, phone_number=phone)
        return WorkerBio.objects.create(
            client_profile=cp,
            category=category,
            cnic=cnic,
            age=28,
            city=city,
            years_of_experience=4,
            verification_status=verification_status,
            is_verified=is_verified,
        )

    def test_super_admin_lists_only_pending_workers_fifo_with_city_and_category_filters(self):
        self.client.force_authenticate(user=self.super_admin)

        r_all = self.client.get(self.pending_url)
        self.assertEqual(r_all.status_code, status.HTTP_200_OK)
        self.assertEqual([w['id'] for w in r_all.data], [self.w_pending_lhr.id, self.w_pending_khi.id])
        self.assertEqual(r_all.data[0]['cnic'], '35202-7171711-1')
        self.assertEqual(r_all.data[0]['phone_number'], '03161112233')

        r_city = self.client.get(f'{self.pending_url}?city=karachi')
        self.assertEqual([w['id'] for w in r_city.data], [self.w_pending_khi.id])

        r_cat = self.client.get(f'{self.pending_url}?category={self.cat_plumbing.id}')
        self.assertEqual([w['id'] for w in r_cat.data], [self.w_pending_lhr.id])

        r_bad_cat = self.client.get(f'{self.pending_url}?category=notanumber')
        self.assertEqual(r_bad_cat.status_code, status.HTTP_200_OK)
        self.assertEqual(r_bad_cat.data, [])

    def test_super_admin_approves_worker_as_team_member_with_salary(self):
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.post(
            f'/admin-panel/workers/{self.w_pending_lhr.id}/approve/',
            {'worker_type': 'team', 'monthly_salary': '45000.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['worker_type'], 'team')
        self.assertEqual(res.data['monthly_salary'], '45000.00')
        self.assertEqual(res.data['verification_status'], 'approved')
        self.assertTrue(res.data['is_verified'])
        self.assertEqual(res.data['approved_by'], self.super_admin.id)
        self.assertEqual(res.data['approved_by_username'], 'wv_sa')

        self.w_pending_lhr.refresh_from_db()
        self.assertTrue(self.w_pending_lhr.is_verified)
        self.assertEqual(self.w_pending_lhr.approved_by_id, self.super_admin.id)

    def test_super_admin_approves_worker_as_freelancer_clears_salary(self):
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.post(
            f'/admin-panel/workers/{self.w_pending_khi.id}/approve/',
            {'worker_type': 'freelancer', 'monthly_salary': '50000.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['worker_type'], 'freelancer')
        self.assertIsNone(res.data['monthly_salary'])
        self.assertEqual(res.data['verification_status'], 'approved')
        self.assertTrue(res.data['is_verified'])
        self.assertEqual(res.data['approved_by'], self.super_admin.id)

    def test_approve_team_without_salary_or_invalid_salary_rejected(self):
        self.client.force_authenticate(user=self.super_admin)
        url = f'/admin-panel/workers/{self.w_pending_lhr.id}/approve/'

        r_no_sal = self.client.post(url, {'worker_type': 'team'}, format='json')
        self.assertEqual(r_no_sal.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('monthly_salary', r_no_sal.data)

        r_zero_sal = self.client.post(url, {'worker_type': 'team', 'monthly_salary': '0.00'}, format='json')
        self.assertEqual(r_zero_sal.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('monthly_salary', r_zero_sal.data)

        r_bad_type = self.client.post(url, {'worker_type': 'contractor'}, format='json')
        self.assertEqual(r_bad_type.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('worker_type', r_bad_type.data)

    def test_approve_rejected_when_not_pending_or_category_inactive(self):
        self.client.force_authenticate(user=self.super_admin)

        for w in [self.w_approved, self.w_rejected]:
            res = self.client.post(
                f'/admin-panel/workers/{w.id}/approve/',
                {'worker_type': 'freelancer'},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        w_inactive_cat = self._make_worker(
            username='w_inact_cat',
            phone='03165556677',
            cnic='35202-7171715-5',
            city='Lahore',
            category=self.cat_inactive,
            verification_status='pending',
        )
        res_inact = self.client.post(
            f'/admin-panel/workers/{w_inactive_cat.id}/approve/',
            {'worker_type': 'freelancer'},
            format='json',
        )
        self.assertEqual(res_inact.status_code, status.HTTP_400_BAD_REQUEST)

    def test_super_admin_rejects_pending_worker_and_blocks_non_pending(self):
        self.client.force_authenticate(user=self.super_admin)

        res = self.client.post(f'/admin-panel/workers/{self.w_pending_lhr.id}/reject/', format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['verification_status'], 'rejected')
        self.assertFalse(res.data['is_verified'])
        self.assertIsNone(res.data['approved_by'])
        self.assertIsNone(res.data['monthly_salary'])

        for w in [self.w_approved, self.w_rejected]:
            r_bad = self.client.post(f'/admin-panel/workers/{w.id}/reject/', format='json')
            self.assertEqual(r_bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_access_control_and_unauthenticated_rejected(self):
        approve_url = f'/admin-panel/workers/{self.w_pending_lhr.id}/approve/'
        reject_url = f'/admin-panel/workers/{self.w_pending_lhr.id}/reject/'

        self.assertEqual(self.client.get(self.pending_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(approve_url, {'worker_type': 'freelancer'}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(reject_url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.dispatcher, self.finance_admin, self.plain_client]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.pending_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(approve_url, {'worker_type': 'freelancer'}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(reject_url, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_method_guards_and_404(self):
        self.client.force_authenticate(user=self.super_admin)
        self.assertEqual(self.client.post(self.pending_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(f'/admin-panel/workers/{self.w_pending_lhr.id}/approve/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(f'/admin-panel/workers/{self.w_pending_lhr.id}/reject/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.post('/admin-panel/workers/999999/approve/', {'worker_type': 'freelancer'}, format='json').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post('/admin-panel/workers/999999/reject/', format='json').status_code, status.HTTP_404_NOT_FOUND)


class AdminStaffManagementTests(APITestCase):
    url = '/admin-panel/staff/'

    def setUp(self):
        cache.clear()
        self.password = 'Str0ngPass!99'

        g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='st_sa',
            email='st_sa@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.super_admin.groups.add(g_super)

        self.dispatcher = User.objects.create_user(
            username='st_disp',
            email='st_disp@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.dispatcher.groups.add(g_disp)

        self.finance_admin = User.objects.create_user(
            username='st_fin',
            email='st_fin@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self.finance_admin.groups.add(g_fin)

        self.plain_client = User.objects.create_user(
            username='st_client',
            email='st_client@quickhire.pk',
            password=self.password,
        )

    def test_super_admin_creates_staff_and_new_staff_can_login(self):
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.post(
            self.url,
            {
                'username': 'new_dispatcher',
                'email': 'New.Disp@QuickHire.pk',
                'first_name': '  Zeeshan ',
                'last_name': ' Haider ',
                'password': 'UniqueStaff#2026',
                'role': GROUP_DISPATCHER,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['username'], 'new_dispatcher')
        self.assertEqual(res.data['email'], 'new.disp@quickhire.pk')
        self.assertEqual(res.data['first_name'], 'Zeeshan')
        self.assertEqual(res.data['last_name'], 'Haider')
        self.assertTrue(res.data['is_staff'])
        self.assertTrue(res.data['is_active'])
        self.assertEqual(res.data['roles'], [GROUP_DISPATCHER])
        self.assertNotIn('password', res.data)

        created = User.objects.get(pk=res.data['id'])
        self.assertFalse(created.is_superuser)

        # Verify newly created staff can immediately log in via /Client/login/
        self.client.force_authenticate(user=None)
        login_res = self.client.post(
            '/Client/login/',
            {'email': 'new.disp@quickhire.pk', 'password': 'UniqueStaff#2026'},
            format='json',
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertTrue(login_res.data['is_staff'])
        self.assertEqual(login_res.data['admin_roles'], [GROUP_DISPATCHER])

    def test_super_admin_lists_staff_and_filters_by_role(self):
        self.client.force_authenticate(user=self.super_admin)

        r_all = self.client.get(self.url)
        self.assertEqual(r_all.status_code, status.HTTP_200_OK)
        ids = {u['id'] for u in r_all.data}
        self.assertEqual(ids, {self.super_admin.id, self.dispatcher.id, self.finance_admin.id})
        self.assertNotIn(self.plain_client.id, ids)

        r_disp = self.client.get(f'{self.url}?role=Dispatcher')
        self.assertEqual([u['id'] for u in r_disp.data], [self.dispatcher.id])

    def test_duplicate_username_email_weak_password_and_invalid_role_rejected(self):
        self.client.force_authenticate(user=self.super_admin)
        base = {
            'username': 'staff_valid',
            'email': 'valid_staff@quickhire.pk',
            'first_name': 'Sana',
            'last_name': 'Khan',
            'password': 'StrongStaff!2026',
            'role': GROUP_FINANCE,
        }

        r_dup_u = self.client.post(self.url, {**base, 'username': 'ST_SA'}, format='json')
        self.assertEqual(r_dup_u.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', r_dup_u.data)

        r_dup_e = self.client.post(self.url, {**base, 'email': 'ST_DISP@quickhire.pk'}, format='json')
        self.assertEqual(r_dup_e.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', r_dup_e.data)

        r_weak_pw = self.client.post(self.url, {**base, 'password': '12345678'}, format='json')
        self.assertEqual(r_weak_pw.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', r_weak_pw.data)

        r_sim_pw = self.client.post(self.url, {**base, 'password': 'staff_valid1'}, format='json')
        self.assertEqual(r_sim_pw.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', r_sim_pw.data)

        r_bad_role = self.client.post(self.url, {**base, 'role': 'Root'}, format='json')
        self.assertEqual(r_bad_role.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('role', r_bad_role.data)

    def test_non_super_admin_and_unauthenticated_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.dispatcher, self.finance_admin, self.plain_client]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(self.url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_method_not_allowed(self):
        self.client.force_authenticate(user=self.super_admin)
        self.assertEqual(self.client.delete(self.url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class AdminDispatchTests(APITestCase):
    alerts_url = '/admin-panel/dispatch/alerts/'
    live_url = '/admin-panel/dispatch/live/'

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)

        g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='dp_sa', email='dp_sa@quickhire.pk', password=self.password, is_staff=True
        )
        self.super_admin.groups.add(g_super)

        self.dispatcher = User.objects.create_user(
            username='dp_disp', email='dp_disp@quickhire.pk', password=self.password, is_staff=True
        )
        self.dispatcher.groups.add(g_disp)

        self.finance_admin = User.objects.create_user(
            username='dp_fin', email='dp_fin@quickhire.pk', password=self.password, is_staff=True
        )
        self.finance_admin.groups.add(g_fin)

        self.client_user = User.objects.create_user(
            username='dp_client', email='dp_client@quickhire.pk', first_name='Nadeem', last_name='Shah', password=self.password
        )
        self.client_cp = ClientProfile.objects.create(user=self.client_user, phone_number='03171112233')

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing', slug='plumbing-dp', pro_fixed_price=Decimal('1500.00'), price_unit='hour', is_active=True
        )
        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair', slug='ac-dp', pro_fixed_price=Decimal('2500.00'), price_unit='flat', is_active=True
        )

        # Verified workers in Lahore/Plumbing
        self.w1_bio = self._make_worker('dp_w1', '03172223344', '35202-8181811-1', 'Lahore', self.cat_plumbing, 'team')
        self.w2_bio = self._make_worker('dp_w2', '03173334455', '35202-8181812-2', 'Lahore', self.cat_plumbing, 'freelancer')
        self.w_unverified = self._make_worker(
            'dp_w_unv', '03174445566', '35202-8181813-3', 'Lahore', self.cat_plumbing, 'freelancer', verified=False
        )
        self.w_karachi = self._make_worker('dp_w_khi', '03175556677', '35202-8181814-4', 'Karachi', self.cat_plumbing, 'team')
        self.w_ac = self._make_worker('dp_w_ac', '03176667788', '35202-8181815-5', 'Lahore', self.cat_ac, 'team')

    def _make_worker(self, username, phone, cnic, city, category, wtype, verified=True):
        u = User.objects.create_user(username=username, email=f'{username}@quickhire.pk', password=self.password)
        cp = ClientProfile.objects.create(user=u, phone_number=phone)
        return WorkerBio.objects.create(
            client_profile=cp,
            category=category,
            cnic=cnic,
            age=29,
            city=city,
            worker_type=wtype,
            verification_status='approved' if verified else 'pending',
            is_verified=verified,
        )

    def _make_req(
        self,
        *,
        client_cp=None,
        category=None,
        city='Lahore',
        tier='freelancer',
        status_val='open_for_bids',
        assigned_worker=None,
        sched_date=None,
        sched_time=time(14, 0),
        offered_price='1200.00',
        agreed_price=None,
        timeout_delta_minutes=None,
    ):
        timeout_at = (
            timezone.now() + timedelta(minutes=timeout_delta_minutes)
            if timeout_delta_minutes is not None
            else None
        )
        return ServiceRequest.objects.create(
            client=client_cp or self.client_cp,
            category=category or self.cat_plumbing,
            assigned_worker=assigned_worker,
            tier=tier,
            description='Fix pipe',
            city=city,
            area='DHA',
            address='House 10',
            scheduled_date=sched_date or self.tomorrow,
            scheduled_time=sched_time,
            payment_method='cash',
            offered_price=Decimal(offered_price) if offered_price is not None else None,
            agreed_price=Decimal(agreed_price) if agreed_price is not None else None,
            status=status_val,
            timeout_alert_at=timeout_at,
        )

    def test_dispatch_alerts_returns_only_timed_out_unassigned_open_requests(self):
        alert_oldest = self._make_req(timeout_delta_minutes=-30)
        alert_recent = self._make_req(city='Karachi', category=self.cat_ac, timeout_delta_minutes=-5)
        # Should NOT appear in alerts
        self._make_req(timeout_delta_minutes=10)  # not timed out yet
        self._make_req(status_val='assigned', assigned_worker=self.w1_bio, timeout_delta_minutes=-20)
        self._make_req(status_val='waiting_client_fallback', timeout_delta_minutes=-20)
        self._make_req(status_val='cancelled', timeout_delta_minutes=-20)

        self.client.force_authenticate(user=self.dispatcher)
        res = self.client.get(self.alerts_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([r['id'] for r in res.data], [alert_oldest.id, alert_recent.id])
        self.assertEqual(res.data[0]['client_phone'], '03171112233')

        r_city = self.client.get(f'{self.alerts_url}?city=lahore')
        self.assertEqual([r['id'] for r in r_city.data], [alert_oldest.id])

        r_cat = self.client.get(f'{self.alerts_url}?category={self.cat_ac.id}')
        self.assertEqual([r['id'] for r in r_cat.data], [alert_recent.id])

        r_bad_cat = self.client.get(f'{self.alerts_url}?category=abc')
        self.assertEqual(r_bad_cat.data, [])

    def test_dispatch_live_board_returns_active_requests_and_supports_filters(self):
        r_open = self._make_req(status_val='open_for_bids', sched_time=time(10, 0))
        r_assigned = self._make_req(
            status_val='assigned', assigned_worker=self.w1_bio, tier='pro', sched_time=time(12, 0), agreed_price='1500.00'
        )
        r_prog = self._make_req(
            status_val='in_progress', assigned_worker=self.w2_bio, city='Karachi', sched_time=time(16, 0), agreed_price='1200.00'
        )
        r_comp = self._make_req(status_val='completed', assigned_worker=self.w1_bio, agreed_price='1500.00')
        self._make_req(status_val='cancelled')

        self.client.force_authenticate(user=self.dispatcher)
        res_default = self.client.get(self.live_url)
        self.assertEqual(res_default.status_code, status.HTTP_200_OK)
        self.assertEqual([r['id'] for r in res_default.data], [r_open.id, r_assigned.id, r_prog.id])

        res_completed = self.client.get(f'{self.live_url}?status=completed')
        self.assertEqual([r['id'] for r in res_completed.data], [r_comp.id])

        res_tier = self.client.get(f'{self.live_url}?tier=pro')
        self.assertEqual([r['id'] for r in res_tier.data], [r_assigned.id])

        res_city = self.client.get(f'{self.live_url}?city=karachi')
        self.assertEqual([r['id'] for r in res_city.data], [r_prog.id])

    def test_dispatcher_and_super_admin_can_manually_assign_open_request(self):
        req = self._make_req(status_val='open_for_bids', offered_price='1300.00', timeout_delta_minutes=-10)
        pending_offer = Offer.objects.create(
            service_request=req, worker=self.w2_bio, proposed_price=Decimal('1350.00'), status='pending'
        )

        self.client.force_authenticate(user=self.dispatcher)
        res = self.client.post(
            f'/admin-panel/dispatch/requests/{req.id}/assign/',
            {'worker_id': self.w1_bio.id},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'assigned')
        self.assertEqual(res.data['assigned_worker'], self.w1_bio.id)
        self.assertEqual(res.data['assigned_by'], self.dispatcher.id)
        self.assertEqual(res.data['assigned_by_username'], 'dp_disp')
        self.assertEqual(res.data['agreed_price'], '1300.00')
        self.assertIsNone(res.data['timeout_alert_at'])
        self.assertIsNotNone(res.data['assigned_at'])

        pending_offer.refresh_from_db()
        self.assertEqual(pending_offer.status, 'rejected')

    def test_dispatcher_can_reassign_assigned_request_with_custom_price(self):
        req = self._make_req(
            status_val='assigned', assigned_worker=self.w1_bio, tier='pro', offered_price=None, agreed_price='1500.00'
        )
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.post(
            f'/admin-panel/dispatch/requests/{req.id}/assign/',
            {'worker_id': self.w2_bio.id, 'agreed_price': '1650.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['assigned_worker'], self.w2_bio.id)
        self.assertEqual(res.data['assigned_by'], self.super_admin.id)
        self.assertEqual(res.data['agreed_price'], '1650.00')

    def test_assign_blocks_double_booked_worker_within_2_hours(self):
        # w1 already has an assigned job tomorrow at 13:00
        self._make_req(status_val='assigned', assigned_worker=self.w1_bio, sched_time=time(13, 0), agreed_price='1500.00')
        # New request tomorrow at 14:30 (1.5h away -> conflict!)
        target = self._make_req(status_val='open_for_bids', sched_time=time(14, 30))

        self.client.force_authenticate(user=self.dispatcher)
        res = self.client.post(
            f'/admin-panel/dispatch/requests/{target.id}/assign/',
            {'worker_id': self.w1_bio.id},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('worker_id', res.data)

    def test_assign_rejects_unverified_wrong_city_wrong_category_and_self_worker(self):
        req = self._make_req(status_val='open_for_bids')
        url = f'/admin-panel/dispatch/requests/{req.id}/assign/'
        self.client.force_authenticate(user=self.dispatcher)

        for bad_worker in [self.w_unverified, self.w_karachi, self.w_ac]:
            res = self.client.post(url, {'worker_id': bad_worker.id}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('worker_id', res.data)

        # Self-assignment rejected
        self_req = self._make_req(client_cp=self.w1_bio.client_profile, status_val='open_for_bids')
        res_self = self.client.post(
            f'/admin-panel/dispatch/requests/{self_req.id}/assign/',
            {'worker_id': self.w1_bio.id},
            format='json',
        )
        self.assertEqual(res_self.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('worker_id', res_self.data)

    def test_assign_rejects_in_progress_completed_or_cancelled_requests(self):
        self.client.force_authenticate(user=self.dispatcher)
        for bad_status in ['in_progress', 'completed', 'cancelled']:
            req = self._make_req(status_val=bad_status, assigned_worker=self.w1_bio, agreed_price='1500.00')
            res = self.client.post(
                f'/admin-panel/dispatch/requests/{req.id}/assign/',
                {'worker_id': self.w2_bio.id},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_access_control_allows_dispatcher_and_super_admin_blocks_finance_and_clients(self):
        req = self._make_req(status_val='open_for_bids')
        assign_url = f'/admin-panel/dispatch/requests/{req.id}/assign/'

        self.assertEqual(self.client.get(self.alerts_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(self.live_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(assign_url, {'worker_id': self.w1_bio.id}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.finance_admin, self.client_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.alerts_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get(self.live_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(assign_url, {'worker_id': self.w1_bio.id}, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_method_guards_and_404(self):
        req = self._make_req(status_val='open_for_bids')
        self.client.force_authenticate(user=self.dispatcher)
        self.assertEqual(self.client.post(self.alerts_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.post(self.live_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(f'/admin-panel/dispatch/requests/{req.id}/assign/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(
            self.client.post('/admin-panel/dispatch/requests/999999/assign/', {'worker_id': self.w1_bio.id}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )


class AdminFinanceTests(APITestCase):
    payments_url = '/admin-panel/finance/payments/'
    dues_url = '/admin-panel/finance/dues/'
    payouts_url = '/admin-panel/finance/payouts/'

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        g_super = Group.objects.create(name=GROUP_SUPER_ADMIN)
        g_disp = Group.objects.create(name=GROUP_DISPATCHER)
        g_fin = Group.objects.create(name=GROUP_FINANCE)

        self.super_admin = User.objects.create_user(
            username='af_sa', email='af_sa@quickhire.pk', password=self.password, is_staff=True
        )
        self.super_admin.groups.add(g_super)

        self.finance_admin = User.objects.create_user(
            username='af_fin', email='af_fin@quickhire.pk', password=self.password, is_staff=True
        )
        self.finance_admin.groups.add(g_fin)

        self.dispatcher = User.objects.create_user(
            username='af_disp', email='af_disp@quickhire.pk', password=self.password, is_staff=True
        )
        self.dispatcher.groups.add(g_disp)

        self.client_user = User.objects.create_user(
            username='af_client', email='af_client@quickhire.pk', first_name='Imran', last_name='Butt', password=self.password
        )
        self.client_cp = ClientProfile.objects.create(user=self.client_user, phone_number='03181112233')

        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair', slug='ac-af', pro_fixed_price=Decimal('2500.00'), price_unit='flat', is_active=True
        )

        # Team Member
        u_team = User.objects.create_user(username='af_team', email='af_team@quickhire.pk', password=self.password)
        cp_team = ClientProfile.objects.create(user=u_team, phone_number='03182223344')
        self.team_bio = WorkerBio.objects.create(
            client_profile=cp_team,
            category=self.cat_ac,
            cnic='35202-9191911-1',
            age=30,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            monthly_salary=Decimal('45000.00'),
        )

        # Freelancer
        u_free = User.objects.create_user(username='af_free', email='af_free@quickhire.pk', password=self.password)
        cp_free = ClientProfile.objects.create(user=u_free, phone_number='03183334455')
        self.free_bio = WorkerBio.objects.create(
            client_profile=cp_free,
            category=self.cat_ac,
            cnic='35202-9191912-2',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Unverified worker
        u_unv = User.objects.create_user(username='af_unv', email='af_unv@quickhire.pk', password=self.password)
        cp_unv = ClientProfile.objects.create(user=u_unv, phone_number='03184445566')
        self.unv_bio = WorkerBio.objects.create(
            client_profile=cp_unv,
            category=self.cat_ac,
            cnic='35202-9191913-3',
            age=25,
            city='Lahore',
            worker_type='team',
            verification_status='pending',
            is_verified=False,
        )

    def _make_payment(
        self,
        *,
        worker,
        method='cash',
        status_val='paid',
        tier='freelancer',
        amount='1000.00',
        worker_confirmed=False,
        client_confirmed=False,
        age_hours=0,
    ):
        amt = Decimal(amount)
        is_team = worker.worker_type == 'team'
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_ac,
            assigned_worker=worker,
            tier=tier,
            description='AC checkup',
            city='Lahore',
            area='DHA',
            address='House 1',
            scheduled_date=self.today,
            scheduled_time=time(11, 0),
            payment_method=method,
            agreed_price=amt,
            status='completed',
        )
        p = Payment.objects.create(
            service_request=req,
            amount=amt,
            commission_rate=Decimal('0.00') if is_team else Decimal('15.00'),
            commission_amount=Decimal('0.00') if is_team else (amt * Decimal('0.15')),
            worker_earning=Decimal('0.00') if is_team else (amt * Decimal('0.85')),
            method=method,
            status=status_val,
            worker_cash_confirmed=worker_confirmed,
            client_cash_confirmed=client_confirmed,
        )
        if age_hours:
            Payment.objects.filter(pk=p.pk).update(updated_at=timezone.now() - timedelta(hours=age_hours))
            p.refresh_from_db()
        return p

    def test_finance_payments_list_filters_and_flags_stale_cash_payments(self):
        p_paid_online = self._make_payment(worker=self.team_bio, method='online', status_val='paid', tier='pro', amount='2500.00')
        p_stale_cash = self._make_payment(
            worker=self.free_bio,
            method='cash',
            status_val='pending',
            tier='freelancer',
            amount='1000.00',
            worker_confirmed=True,
            client_confirmed=False,
            age_hours=30,
        )

        self.client.force_authenticate(user=self.finance_admin)
        res_all = self.client.get(self.payments_url)
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        by_id = {p['id']: p for p in res_all.data}
        # Stale cash payment must have been auto-escalated to 'disputed'
        self.assertEqual(by_id[p_stale_cash.id]['status'], 'disputed')
        self.assertEqual(by_id[p_paid_online.id]['status'], 'paid')

        r_disputed = self.client.get(f'{self.payments_url}?status=disputed')
        self.assertEqual([p['id'] for p in r_disputed.data], [p_stale_cash.id])

        r_pro = self.client.get(f'{self.payments_url}?tier=pro&method=online')
        self.assertEqual([p['id'] for p in r_pro.data], [p_paid_online.id])

    def test_finance_dues_list_and_filters(self):
        p1 = self._make_payment(worker=self.free_bio, method='cash', status_val='paid')
        p2 = self._make_payment(worker=self.team_bio, method='cash', status_val='paid', tier='pro', amount='2500.00')
        d1 = WorkerDue.objects.create(
            payment=p1, worker=self.free_bio, amount_due=Decimal('150.00'), due_type='freelancer_commission', status='unpaid'
        )
        d2 = WorkerDue.objects.create(
            payment=p2, worker=self.team_bio, amount_due=Decimal('2500.00'), due_type='team_full_cash', status='settled', settled_at=timezone.now()
        )

        self.client.force_authenticate(user=self.finance_admin)
        self.assertEqual(len(self.client.get(self.dues_url).data), 2)
        self.assertEqual([d['id'] for d in self.client.get(f'{self.dues_url}?status=unpaid').data], [d1.id])
        self.assertEqual([d['id'] for d in self.client.get(f'{self.dues_url}?due_type=team_full_cash').data], [d2.id])
        self.assertEqual([d['id'] for d in self.client.get(f'{self.dues_url}?worker={self.free_bio.id}').data], [d1.id])
        self.assertEqual(self.client.get(f'{self.dues_url}?worker=abc').data, [])

    def test_finance_admin_settles_unpaid_due_and_blocks_double_settle(self):
        p1 = self._make_payment(worker=self.free_bio, method='cash', status_val='paid')
        due = WorkerDue.objects.create(
            payment=p1, worker=self.free_bio, amount_due=Decimal('150.00'), due_type='freelancer_commission', status='unpaid'
        )
        url = f'/admin-panel/finance/dues/{due.id}/settle/'

        self.client.force_authenticate(user=self.finance_admin)
        res = self.client.post(url, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'settled')
        self.assertEqual(res.data['settled_by'], self.finance_admin.id)
        self.assertEqual(res.data['settled_by_username'], 'af_fin')
        self.assertIsNotNone(res.data['settled_at'])

        # Double settle blocked -> 400
        res_again = self.client.post(url, format='json')
        self.assertEqual(res_again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_finance_admin_creates_team_monthly_salary_with_default_amount_and_blocks_duplicate_month(self):
        self.client.force_authenticate(user=self.finance_admin)
        res = self.client.post(
            self.payouts_url,
            {'worker_id': self.team_bio.id, 'payout_type': 'monthly_salary', 'period_month': '2026-12'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['amount'], '45000.00')
        self.assertEqual(res.data['period_month'], '2026-12')
        self.assertEqual(res.data['status'], 'pending')
        self.assertIsNone(res.data['processed_by'])

        # Duplicate month for same Team Member -> clean 400
        res_dup = self.client.post(
            self.payouts_url,
            {'worker_id': self.team_bio.id, 'payout_type': 'monthly_salary', 'period_month': '2026-12'},
            format='json',
        )
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('period_month', res_dup.data)

    def test_finance_admin_creates_freelancer_payout_and_validates_mismatched_types(self):
        self.client.force_authenticate(user=self.finance_admin)
        res = self.client.post(
            self.payouts_url,
            {'worker_id': self.free_bio.id, 'payout_type': 'freelancer_payout', 'amount': '1700.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['amount'], '1700.00')
        self.assertIsNone(res.data['period_month'])
        self.assertEqual(res.data['status'], 'pending')

        # Invalid cases
        invalid_payloads = [
            {'worker_id': self.free_bio.id, 'payout_type': 'monthly_salary', 'period_month': '2026-12', 'amount': '40000.00'},
            {'worker_id': self.team_bio.id, 'payout_type': 'freelancer_payout', 'amount': '1000.00'},
            {'worker_id': self.team_bio.id, 'payout_type': 'monthly_salary', 'period_month': '2026-13'},
            {'worker_id': self.team_bio.id, 'payout_type': 'monthly_salary'},
            {'worker_id': self.free_bio.id, 'payout_type': 'freelancer_payout'},
            {'worker_id': self.unv_bio.id, 'payout_type': 'monthly_salary', 'period_month': '2026-12', 'amount': '30000.00'},
        ]
        for payload in invalid_payloads:
            r = self.client.post(self.payouts_url, payload, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f"Expected 400 for {payload}")

    def test_finance_payouts_list_filters(self):
        p_sal = Payout.objects.create(
            worker=self.team_bio, payout_type='monthly_salary', amount=Decimal('45000.00'), period_month='2026-12', status='pending'
        )
        p_free = Payout.objects.create(
            worker=self.free_bio, payout_type='freelancer_payout', amount=Decimal('850.00'), status='paid', paid_at=timezone.now()
        )

        self.client.force_authenticate(user=self.super_admin)
        self.assertEqual(len(self.client.get(self.payouts_url).data), 2)
        self.assertEqual([p['id'] for p in self.client.get(f'{self.payouts_url}?status=paid').data], [p_free.id])
        self.assertEqual([p['id'] for p in self.client.get(f'{self.payouts_url}?payout_type=monthly_salary&period_month=2026-12').data], [p_sal.id])
        self.assertEqual([p['id'] for p in self.client.get(f'{self.payouts_url}?worker={self.free_bio.id}').data], [p_free.id])
        self.assertEqual(self.client.get(f'{self.payouts_url}?worker=xyz').data, [])

    def test_finance_admin_marks_payout_paid_and_blocks_double_mark_paid(self):
        payout = Payout.objects.create(
            worker=self.team_bio, payout_type='monthly_salary', amount=Decimal('45000.00'), period_month='2026-12', status='pending'
        )
        url = f'/admin-panel/finance/payouts/{payout.id}/mark-paid/'

        self.client.force_authenticate(user=self.finance_admin)
        res = self.client.post(url, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'paid')
        self.assertEqual(res.data['processed_by'], self.finance_admin.id)
        self.assertEqual(res.data['processed_by_username'], 'af_fin')
        self.assertIsNotNone(res.data['paid_at'])

        res_again = self.client.post(url, format='json')
        self.assertEqual(res_again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_access_control_allows_finance_and_super_admin_blocks_dispatcher_and_clients(self):
        p = self._make_payment(worker=self.free_bio, method='cash', status_val='paid')
        due = WorkerDue.objects.create(payment=p, worker=self.free_bio, amount_due=Decimal('150.00'), due_type='freelancer_commission')
        payout = Payout.objects.create(worker=self.free_bio, payout_type='freelancer_payout', amount=Decimal('850.00'))

        settle_url = f'/admin-panel/finance/dues/{due.id}/settle/'
        mark_paid_url = f'/admin-panel/finance/payouts/{payout.id}/mark-paid/'

        # Unauthenticated -> 401
        self.assertEqual(self.client.get(self.payments_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(self.dues_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(settle_url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(self.payouts_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(mark_paid_url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        # Dispatcher & plain client -> 403
        for user in [self.dispatcher, self.client_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(self.payments_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get(self.dues_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(settle_url, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get(self.payouts_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(self.payouts_url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post(mark_paid_url, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_method_guards_and_404(self):
        p = self._make_payment(worker=self.free_bio, method='cash', status_val='paid')
        due = WorkerDue.objects.create(payment=p, worker=self.free_bio, amount_due=Decimal('150.00'), due_type='freelancer_commission')
        payout = Payout.objects.create(worker=self.free_bio, payout_type='freelancer_payout', amount=Decimal('850.00'))

        self.client.force_authenticate(user=self.finance_admin)
        self.assertEqual(self.client.post(self.payments_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.post(self.dues_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete(self.payouts_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(f'/admin-panel/finance/dues/{due.id}/settle/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(f'/admin-panel/finance/payouts/{payout.id}/mark-paid/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.post('/admin-panel/finance/dues/999999/settle/', format='json').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post('/admin-panel/finance/payouts/999999/mark-paid/', format='json').status_code, status.HTTP_404_NOT_FOUND)
