from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from Client.models import ClientProfile
from admin_panel.models import ServiceCategory
from .models import WorkerBio


class WorkerBioCreateTests(APITestCase):
    url = '/worker/bio/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='worker_applicant',
            email='applicant@quickhire.pk',
            password=self.password,
            first_name='Ali',
            last_name='Raza',
        )
        self.client_profile = ClientProfile.objects.create(
            user=self.user,
            phone_number='03001112233',
        )
        self.active_cat = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1200.00'),
            price_unit='hour',
            is_active=True,
        )
        self.inactive_cat = ServiceCategory.objects.create(
            name='Legacy Trade',
            slug='legacy-trade',
            pro_fixed_price=Decimal('1000.00'),
            price_unit='flat',
            is_active=False,
        )
        self.valid_payload = {
            'cnic': '3520212345671',
            'age': 28,
            'gender': 'M',
            'city': '  Lahore ',
            'area': ' DHA ',
            'category': self.active_cat.id,
            'years_of_experience': 5,
            'bio': 'Experienced residential plumber.',
        }

    def _authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def test_create_worker_bio_success_and_normalizes_cnic(self):
        self._authenticate()
        res = self.client.post(self.url, self.valid_payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(WorkerBio.objects.count(), 1)
        self.assertEqual(res.data['cnic'], '35202-1234567-1')
        self.assertEqual(res.data['city'], 'Lahore')
        self.assertEqual(res.data['area'], 'DHA')
        self.assertEqual(res.data['category_name'], 'Plumbing')
        self.assertEqual(res.data['verification_status'], 'pending')
        self.assertFalse(res.data['is_verified'])
        self.assertEqual(res.data['worker_type'], 'freelancer')

        bio = WorkerBio.objects.first()
        self.assertIsNone(bio.monthly_salary)
        self.assertIsNone(bio.approved_by)

    def test_tampering_admin_only_fields_is_ignored(self):
        self._authenticate()
        tampered = {
            **self.valid_payload,
            'worker_type': 'team',
            'verification_status': 'approved',
            'is_verified': True,
            'monthly_salary': '50000.00',
            'average_rating': '5.00',
        }
        res = self.client.post(self.url, tampered, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        bio = WorkerBio.objects.first()
        self.assertEqual(bio.worker_type, 'freelancer')
        self.assertEqual(bio.verification_status, 'pending')
        self.assertFalse(bio.is_verified)
        self.assertIsNone(bio.monthly_salary)
        self.assertEqual(bio.average_rating, Decimal('0.00'))

    def test_duplicate_application_by_same_user_rejected(self):
        self._authenticate()
        r1 = self.client.post(self.url, self.valid_payload, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)

        r2 = self.client.post(
            self.url,
            {**self.valid_payload, 'cnic': '35202-9999999-9'},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_cnic_in_different_format_rejected(self):
        self._authenticate()
        self.client.post(self.url, self.valid_payload, format='json')

        user2 = User.objects.create_user(
            username='worker_2',
            email='w2@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=user2, phone_number='03009998877')
        self._authenticate(user2)

        res = self.client.post(
            self.url,
            {**self.valid_payload, 'cnic': '35202-1234567-1'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('cnic', res.data)

    def test_invalid_cnic_rejected(self):
        self._authenticate()
        for bad_cnic in ['12345', '35202-1234567-A', '35202-1234567-123']:
            res = self.client.post(
                self.url,
                {**self.valid_payload, 'cnic': bad_cnic},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('cnic', res.data)

    def test_inactive_category_rejected(self):
        self._authenticate()
        res = self.client.post(
            self.url,
            {**self.valid_payload, 'category': self.inactive_cat.id},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', res.data)

    def test_invalid_age_rejected(self):
        self._authenticate()
        for bad_age in [17, 101]:
            res = self.client.post(
                self.url,
                {**self.valid_payload, 'age': bad_age},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('age', res.data)

    def test_blank_city_rejected(self):
        self._authenticate()
        res = self.client.post(
            self.url,
            {**self.valid_payload, 'city': '   '},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', res.data)

    def test_city_whitelist_normalizes_case_and_rejects_unsupported(self):
        self._authenticate()
        bad_res = self.client.post(
            self.url,
            {**self.valid_payload, 'city': 'Sialkot'},
            format='json',
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', bad_res.data)

        ok_res = self.client.post(
            self.url,
            {**self.valid_payload, 'city': '  rAwAlPiNdI  '},
            format='json',
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ok_res.data['city'], 'Rawalpindi')

    def test_experience_cannot_exceed_age_minus_14_on_create(self):
        self._authenticate()
        # age=18 -> max valid experience is 4; 5 must fail
        bad_res = self.client.post(
            self.url,
            {**self.valid_payload, 'age': 18, 'years_of_experience': 5},
            format='json',
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('years_of_experience', bad_res.data)

        ok_res = self.client.post(
            self.url,
            {**self.valid_payload, 'age': 18, 'years_of_experience': 4},
            format='json',
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ok_res.data['years_of_experience'], 4)

    def test_unauthenticated_and_missing_client_profile_rejected(self):
        # Unauthenticated -> 401
        r_unauth = self.client.post(self.url, self.valid_payload, format='json')
        self.assertEqual(r_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        # User without ClientProfile (e.g., admin-only account) -> 403
        admin_only = User.objects.create_user(
            username='no_profile_admin',
            email='noprofile@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        self._authenticate(admin_only)
        r_no_profile = self.client.post(self.url, self.valid_payload, format='json')
        self.assertEqual(r_no_profile.status_code, status.HTTP_403_FORBIDDEN)


class WorkerBioMeTests(APITestCase):
    url = '/worker/bio/me/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='me_worker',
            email='me_worker@quickhire.pk',
            password=self.password,
        )
        self.client_profile = ClientProfile.objects.create(
            user=self.user,
            phone_number='03002223344',
        )
        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1200.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_electric = ServiceCategory.objects.create(
            name='Electrician',
            slug='electrician',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )
        self.cat_inactive = ServiceCategory.objects.create(
            name='Old Trade',
            slug='old-trade',
            pro_fixed_price=Decimal('900.00'),
            price_unit='flat',
            is_active=False,
        )
        self.worker_bio = WorkerBio.objects.create(
            client_profile=self.client_profile,
            category=self.cat_plumbing,
            cnic='35202-1111111-1',
            age=30,
            gender='M',
            city='Lahore',
            area='Gulberg',
            years_of_experience=4,
            bio='Plumber bio',
            worker_type='freelancer',
            verification_status='pending',
            is_verified=False,
        )

    def _authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def test_get_worker_bio_me_success(self):
        self._authenticate()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['cnic'], '35202-1111111-1')
        self.assertEqual(res.data['category_name'], 'Plumbing')
        self.assertEqual(res.data['city'], 'Lahore')
        self.assertEqual(res.data['verification_status'], 'pending')
        self.assertIsNone(res.data['monthly_salary'])

    def test_patch_worker_bio_me_updates_editable_fields(self):
        self._authenticate()
        res = self.client.patch(
            self.url,
            {
                'city': ' Islamabad ',
                'area': ' F-7 ',
                'category': self.cat_electric.id,
                'years_of_experience': 7,
                'bio': 'Updated electrician bio',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['city'], 'Islamabad')
        self.assertEqual(res.data['area'], 'F-7')
        self.assertEqual(res.data['category_name'], 'Electrician')
        self.assertEqual(res.data['years_of_experience'], 7)

    def test_patch_cnic_allowed_while_unverified_and_duplicate_rejected(self):
        # Another worker with a taken CNIC
        u2 = User.objects.create_user(username='other_w', email='ow@qh.pk', password=self.password)
        cp2 = ClientProfile.objects.create(user=u2, phone_number='03007776655')
        WorkerBio.objects.create(
            client_profile=cp2,
            category=self.cat_plumbing,
            cnic='35202-9999999-9',
            age=26,
            city='Lahore',
        )

        self._authenticate()
        # Fixing own CNIC while unverified succeeds and normalizes
        ok_res = self.client.patch(self.url, {'cnic': '3520222222222'}, format='json')
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_res.data['cnic'], '35202-2222222-2')

        # Taking another worker's CNIC fails
        dup_res = self.client.patch(self.url, {'cnic': '3520299999999'}, format='json')
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('cnic', dup_res.data)

    def test_patch_cnic_blocked_after_verification(self):
        self.worker_bio.is_verified = True
        self.worker_bio.verification_status = 'approved'
        self.worker_bio.save()

        self._authenticate()
        res = self.client.patch(self.url, {'cnic': '35202-8888888-8'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('cnic', res.data)

    def test_verified_worker_cannot_change_category_or_city_but_same_value_allowed(self):
        self.worker_bio.is_verified = True
        self.worker_bio.verification_status = 'approved'
        self.worker_bio.save()

        self._authenticate()
        # Changing category fails
        bad_cat = self.client.patch(self.url, {'category': self.cat_electric.id}, format='json')
        self.assertEqual(bad_cat.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', bad_cat.data)

        # Changing city fails
        bad_city = self.client.patch(self.url, {'city': 'Karachi'}, format='json')
        self.assertEqual(bad_city.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', bad_city.data)

        # Sending the SAME category & city (even with different case/spaces) still succeeds
        same_res = self.client.patch(
            self.url,
            {'category': self.cat_plumbing.id, 'city': '  lahore  ', 'bio': 'Updated bio'},
            format='json',
        )
        self.assertEqual(same_res.status_code, status.HTTP_200_OK)
        self.assertEqual(same_res.data['city'], 'Lahore')
        self.assertEqual(same_res.data['bio'], 'Updated bio')

    def test_rejected_worker_resets_to_pending_on_successful_patch_only(self):
        self.worker_bio.verification_status = 'rejected'
        self.worker_bio.is_verified = False
        self.worker_bio.save()

        self._authenticate()
        # Failed PATCH must keep status as rejected
        bad_res = self.client.patch(self.url, {'city': 'UnknownCity'}, format='json')
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.worker_bio.refresh_from_db()
        self.assertEqual(self.worker_bio.verification_status, 'rejected')

        # Successful PATCH resets status back to pending
        ok_res = self.client.patch(self.url, {'bio': 'Fixed application details'}, format='json')
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_res.data['verification_status'], 'pending')
        self.worker_bio.refresh_from_db()
        self.assertEqual(self.worker_bio.verification_status, 'pending')

    def test_patch_city_whitelist_normalizes_and_rejects_unsupported(self):
        self._authenticate()
        bad_res = self.client.patch(self.url, {'city': 'Gujranwala'}, format='json')
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', bad_res.data)

        ok_res = self.client.patch(self.url, {'city': '  faisalabad '}, format='json')
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_res.data['city'], 'Faisalabad')

    def test_patch_experience_checked_against_saved_age_and_vice_versa(self):
        # Saved values: age=30, years_of_experience=4
        self._authenticate()

        # Sending only years_of_experience > saved age (30) - 14 (= 16) -> 400
        bad_exp = self.client.patch(self.url, {'years_of_experience': 17}, format='json')
        self.assertEqual(bad_exp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('years_of_experience', bad_exp.data)

        # Sending valid years_of_experience = 10 -> 200
        ok_exp = self.client.patch(self.url, {'years_of_experience': 10}, format='json')
        self.assertEqual(ok_exp.status_code, status.HTTP_200_OK)

        # Now saved experience=10; lowering only age to 22 (max exp 8) -> 400
        bad_age = self.client.patch(self.url, {'age': 22}, format='json')
        self.assertEqual(bad_age.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('years_of_experience', bad_age.data)

        # Lowering only age to 24 (max exp 10) -> 200
        ok_age = self.client.patch(self.url, {'age': 24}, format='json')
        self.assertEqual(ok_age.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_age.data['age'], 24)

    def test_patch_ignores_read_only_admin_fields(self):
        self._authenticate()
        res = self.client.patch(
            self.url,
            {
                'worker_type': 'team',
                'verification_status': 'approved',
                'is_verified': True,
                'is_available': False,
                'monthly_salary': '60000.00',
                'average_rating': '5.00',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.worker_bio.refresh_from_db()
        self.assertEqual(self.worker_bio.worker_type, 'freelancer')
        self.assertEqual(self.worker_bio.verification_status, 'pending')
        self.assertFalse(self.worker_bio.is_verified)
        self.assertTrue(self.worker_bio.is_available)
        self.assertIsNone(self.worker_bio.monthly_salary)

    def test_patch_invalid_category_city_and_age_rejected(self):
        self._authenticate()
        r1 = self.client.patch(self.url, {'category': self.cat_inactive.id}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', r1.data)

        r2 = self.client.patch(self.url, {'city': '   '}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('city', r2.data)

        r3 = self.client.patch(self.url, {'age': 16}, format='json')
        self.assertEqual(r3.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('age', r3.data)

    def test_put_not_allowed_head_and_options_allowed(self):
        self._authenticate()
        put_res = self.client.put(self.url, {'city': 'Karachi'}, format='json')
        self.assertEqual(put_res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        head_res = self.client.head(self.url)
        opt_res = self.client.options(self.url)
        self.assertEqual(head_res.status_code, status.HTTP_200_OK)
        self.assertEqual(opt_res.status_code, status.HTTP_200_OK)

    def test_client_without_worker_bio_gets_404(self):
        u_client = User.objects.create_user(username='only_client', email='oc@qh.pk', password=self.password)
        ClientProfile.objects.create(user=u_client, phone_number='03003334455')
        self._authenticate(u_client)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_rejected(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class WorkerAvailabilityTests(APITestCase):
    url = '/worker/availability/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.cat = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing',
            pro_fixed_price=Decimal('1200.00'),
            price_unit='hour',
            is_active=True,
        )
        self.team_user = User.objects.create_user(
            username='team_worker',
            email='team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(user=self.team_user, phone_number='03001110001')
        self.team_bio = WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat,
            cnic='35202-0000001-1',
            age=30,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
            is_available=True,
            monthly_salary=Decimal('45000.00'),
        )

    def test_verified_team_member_can_toggle_availability(self):
        self.client.force_authenticate(user=self.team_user)

        off_res = self.client.patch(self.url, {'is_available': False}, format='json')
        self.assertEqual(off_res.status_code, status.HTTP_200_OK)
        self.assertFalse(off_res.data['is_available'])
        self.team_bio.refresh_from_db()
        self.assertFalse(self.team_bio.is_available)

        on_res = self.client.patch(self.url, {'is_available': True}, format='json')
        self.assertEqual(on_res.status_code, status.HTTP_200_OK)
        self.assertTrue(on_res.data['is_available'])
        self.team_bio.refresh_from_db()
        self.assertTrue(self.team_bio.is_available)

    def test_missing_or_invalid_is_available_rejected(self):
        self.client.force_authenticate(user=self.team_user)

        empty_res = self.client.patch(self.url, {}, format='json')
        self.assertEqual(empty_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('is_available', empty_res.data)

        bad_res = self.client.patch(self.url, {'is_available': 'maybe'}, format='json')
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('is_available', bad_res.data)

    def test_freelancer_forbidden_from_toggling_availability(self):
        free_user = User.objects.create_user(username='free_w', email='fw@qh.pk', password=self.password)
        free_cp = ClientProfile.objects.create(user=free_user, phone_number='03001110002')
        WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat,
            cnic='35202-0000002-2',
            age=27,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )
        self.client.force_authenticate(user=free_user)
        res = self.client.patch(self.url, {'is_available': False}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_unverified_team_member_forbidden(self):
        self.team_bio.is_verified = False
        self.team_bio.verification_status = 'pending'
        self.team_bio.save()

        self.client.force_authenticate(user=self.team_user)
        res = self.client.patch(self.url, {'is_available': False}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_client_without_worker_bio_gets_404(self):
        c_user = User.objects.create_user(username='plain_c', email='pc@qh.pk', password=self.password)
        ClientProfile.objects.create(user=c_user, phone_number='03001110003')
        self.client.force_authenticate(user=c_user)
        res = self.client.patch(self.url, {'is_available': False}, format='json')
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_and_put_not_allowed(self):
        self.client.force_authenticate(user=self.team_user)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(
            self.client.put(self.url, {'is_available': False}, format='json').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_unauthenticated_rejected(self):
        res = self.client.patch(self.url, {'is_available': False}, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
