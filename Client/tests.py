import importlib
import io
import shutil
import tempfile

from django.apps import apps as django_apps
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from worker.models import WorkerBio
from .models import ClientProfile
from .utils import normalize_phone


def make_test_image(name='avatar.png', size=(50, 50), fmt='PNG'):
    """Creates a real in-memory image file; BMP with large dims exceeds 2 MB cleanly."""
    buf = io.BytesIO()
    img = Image.new('RGB', size, color=(30, 100, 200))
    img.save(buf, format=fmt)
    content_type = 'image/png' if fmt == 'PNG' else 'image/bmp'
    return SimpleUploadedFile(name, buf.getvalue(), content_type=content_type)


class PhoneNormalizationTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_valid_phone_formats_normalize_to_03xxxxxxxxx(self):
        self.assertEqual(normalize_phone('0300 123-4567'), '03001234567')
        self.assertEqual(normalize_phone('+92 300-1234567'), '03001234567')
        self.assertEqual(normalize_phone('0092 300 1234567'), '03001234567')
        self.assertEqual(normalize_phone('92-300-1234567'), '03001234567')
        self.assertIsNone(normalize_phone(''))
        self.assertIsNone(normalize_phone('   '))
        self.assertIsNone(normalize_phone(None))

    def test_invalid_phone_formats_raise_value_error(self):
        for bad in ['04212345678', '0300123', '+9230012345678', '0300-abc-4567', '+1 555 123 4567']:
            with self.assertRaises(ValueError):
                normalize_phone(bad)

    def test_data_migration_normalizes_and_converts_blank_to_null(self):
        mod = importlib.import_module('Client.migrations.0002_normalize_phone_numbers')
        u1 = User.objects.create_user(username='mig_u1', email='m1@ex.com', password='QuickHire@2026!')
        u2 = User.objects.create_user(username='mig_u2', email='m2@ex.com', password='QuickHire@2026!')
        p1 = ClientProfile.objects.create(user=u1, phone_number='+92 300-1112233')
        p2 = ClientProfile.objects.create(user=u2, phone_number='')

        mod.normalize_existing_phones(django_apps, None)
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.phone_number, '03001112233')
        self.assertIsNone(p2.phone_number)

    def test_data_migration_stops_and_reports_duplicates_without_deleting(self):
        mod = importlib.import_module('Client.migrations.0002_normalize_phone_numbers')
        u1 = User.objects.create_user(username='dup_u1', email='d1@ex.com', password='QuickHire@2026!')
        u2 = User.objects.create_user(username='dup_u2', email='d2@ex.com', password='QuickHire@2026!')
        ClientProfile.objects.create(user=u1, phone_number='03001234567')
        ClientProfile.objects.create(user=u2, phone_number='+92 300-1234567')

        with self.assertRaises(RuntimeError) as ctx:
            mod.normalize_existing_phones(django_apps, None)
        self.assertIn('03001234567', str(ctx.exception))
        # Ensure no data was deleted
        self.assertEqual(ClientProfile.objects.count(), 2)


class ClientRegistrationTests(APITestCase):
    url = '/Client/registration/'

    def setUp(self):
        cache.clear()
        self.temp_media = tempfile.mkdtemp()
        self.valid_payload = {
            'username': 'test_client',
            'email': 'Test_Client@Example.com',
            'password': 'QuickHire@2026!',
            'first_name': 'Ahmed',
            'last_name': 'Khan',
            'phone_number': '+92 300-1234567',
        }

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_registration_returns_jwt_tokens_normalizes_phone_and_works(self):
        response = self.client.post(self.url, self.valid_payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(ClientProfile.objects.count(), 1)
        self.assertNotIn('password', response.data)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['email'], 'test_client@example.com')
        self.assertEqual(response.data['phone_number'], '03001234567')
        self.assertEqual(response.data['client_profile_id'], ClientProfile.objects.first().id)
        self.assertFalse(response.data['is_worker'])

        user = User.objects.get(username='test_client')
        self.assertTrue(user.check_password('QuickHire@2026!'))

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me_res = self.client.get('/Client/me/')
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data['username'], 'test_client')

    def test_registration_blank_phone_stored_as_null_allows_multiple_users(self):
        p1 = {**self.valid_payload, 'username': 'no_phone_1', 'email': 'np1@ex.com', 'phone_number': ''}
        p2 = {**self.valid_payload, 'username': 'no_phone_2', 'email': 'np2@ex.com', 'phone_number': '   '}
        r1 = self.client.post(self.url, p1, format='json')
        r2 = self.client.post(self.url, p2, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(r1.data['phone_number'])
        self.assertIsNone(r2.data['phone_number'])

    def test_registration_invalid_phone_rejected(self):
        payload = {**self.valid_payload, 'phone_number': '04212345678'}
        response = self.client.post(self.url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone_number', response.data)

    def test_duplicate_username_rejected(self):
        self.client.post(self.url, self.valid_payload, format='json')
        payload2 = {
            **self.valid_payload,
            'email': 'other@example.com',
            'phone_number': '03009999999',
        }
        response = self.client.post(self.url, payload2, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data)

    def test_invalid_username_characters_and_length_rejected(self):
        bad_chars = {**self.valid_payload, 'username': 'bad name!'}
        r1 = self.client.post(self.url, bad_chars, format='json')
        self.assertEqual(r1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', r1.data)

        too_long = {**self.valid_payload, 'username': 'a' * 151}
        r2 = self.client.post(self.url, too_long, format='json')
        self.assertEqual(r2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', r2.data)

    def test_field_max_lengths_enforced(self):
        r_fn = self.client.post(self.url, {**self.valid_payload, 'first_name': 'A' * 151}, format='json')
        self.assertEqual(r_fn.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('first_name', r_fn.data)

        r_ln = self.client.post(self.url, {**self.valid_payload, 'last_name': 'B' * 151}, format='json')
        self.assertEqual(r_ln.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('last_name', r_ln.data)

        r_em = self.client.post(
            self.url,
            {**self.valid_payload, 'email': f"{'x' * 245}@example.com"},
            format='json',
        )
        self.assertEqual(r_em.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', r_em.data)

    def test_duplicate_email_case_insensitive_rejected(self):
        self.client.post(self.url, self.valid_payload, format='json')
        payload2 = {
            **self.valid_payload,
            'username': 'other_user',
            'email': 'TEST_CLIENT@example.com',
            'phone_number': '03009999999',
        }
        response = self.client.post(self.url, payload2, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_duplicate_phone_number_detected_after_normalization(self):
        self.client.post(self.url, self.valid_payload, format='json')
        # Same number in different format (0092 prefix)
        payload2 = {
            **self.valid_payload,
            'username': 'other_user',
            'email': 'other@example.com',
            'phone_number': '0092 300 1234567',
        }
        response = self.client.post(self.url, payload2, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone_number', response.data)

    def test_short_password_under_8_chars_rejected(self):
        payload = {**self.valid_payload, 'password': 'Ab1!xyz'}
        response = self.client.post(self.url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', response.data)

    def test_common_and_numeric_passwords_rejected(self):
        for weak_password in ['password123', '12345678']:
            payload = {**self.valid_payload, 'password': weak_password}
            response = self.client.post(self.url, payload, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('password', response.data)

    def test_password_similar_to_user_attributes_rejected_under_password_key(self):
        payload = {**self.valid_payload, 'password': 'test_client2026'}
        response = self.client.post(self.url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', response.data)

    def test_missing_required_field_rejected(self):
        payload = {**self.valid_payload}
        payload.pop('email')
        response = self.client.post(self.url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_registration_profile_picture_under_2mb_accepted(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            img = make_test_image('small.png', size=(60, 60), fmt='PNG')
            payload = {**self.valid_payload, 'profile_picture': img}
            response = self.client.post(self.url, payload, format='multipart')
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertIsNotNone(response.data['profile_picture'])

    def test_registration_profile_picture_over_2mb_rejected(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            # 900x900 RGB BMP is ~2.43 MB (> 2 MB)
            big_img = make_test_image('large.bmp', size=(900, 900), fmt='BMP')
            payload = {**self.valid_payload, 'profile_picture': big_img}
            response = self.client.post(self.url, payload, format='multipart')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('profile_picture', response.data)


class ClientLoginTests(APITestCase):
    url = '/Client/login/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='ahmed_login',
            email='ahmed@quickhire.pk',
            password=self.password,
            first_name='Ahmed',
            last_name='Khan',
        )
        self.client_profile = ClientProfile.objects.create(
            user=self.user,
            phone_number='03001112233',
        )

    def test_login_with_email_returns_jwt_only_no_legacy_token(self):
        response = self.client.post(
            self.url,
            {'email': 'AHMED@QUICKHIRE.PK', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertNotIn('token', response.data)
        self.assertEqual(response.data['client_profile_id'], self.client_profile.id)
        self.assertFalse(response.data['is_worker'])
        self.assertIsNone(response.data['worker_type'])
        self.assertFalse(response.data['is_staff'])
        self.assertEqual(response.data['admin_roles'], [])

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me_res = self.client.get('/Client/me/')
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data['email'], 'ahmed@quickhire.pk')

    def test_login_with_normalized_phone_formats_success(self):
        for phone_input in ['03001112233', '+92 300-1112233', '00923001112233', '92-300-1112233']:
            cache.clear()
            response = self.client.post(
                self.url,
                {'phone_number': phone_input, 'password': self.password},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn('access', response.data)
            self.assertNotIn('token', response.data)
            self.assertEqual(response.data['email'], 'ahmed@quickhire.pk')

    def test_login_with_invalid_phone_format_rejected(self):
        response = self.client.post(
            self.url,
            {'phone_number': '12345', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone_number', response.data)

    def test_login_with_username_only_rejected(self):
        response = self.client.post(
            self.url,
            {'username': 'ahmed_login', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_worker_login_returns_worker_role_claims(self):
        worker_bio = WorkerBio.objects.create(
            client_profile=self.client_profile,
            cnic='35202-1111111-1',
            age=29,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )
        response = self.client.post(
            self.url,
            {'email': 'ahmed@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['is_worker'])
        self.assertEqual(response.data['worker_bio_id'], worker_bio.id)
        self.assertEqual(response.data['worker_type'], 'team')
        self.assertEqual(response.data['verification_status'], 'approved')
        self.assertTrue(response.data['is_verified'])

    def test_admin_login_returns_staff_and_group_roles(self):
        dispatcher_group = Group.objects.create(name='Dispatcher')
        admin_user = User.objects.create_user(
            username='dispatcher_1',
            email='dispatcher@quickhire.pk',
            password=self.password,
            is_staff=True,
        )
        admin_user.groups.add(dispatcher_group)

        response = self.client.post(
            self.url,
            {'email': 'dispatcher@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['is_staff'])
        self.assertEqual(response.data['admin_roles'], ['Dispatcher'])
        self.assertIsNone(response.data['client_profile_id'])

    def test_wrong_password_returns_generic_error(self):
        response = self.client.post(
            self.url,
            {'email': 'ahmed@quickhire.pk', 'password': 'WrongPassword@99'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Invalid credentials.', str(response.data))

    def test_unknown_email_returns_same_generic_error(self):
        response = self.client.post(
            self.url,
            {'email': 'nobody@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Invalid credentials.', str(response.data))

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.post(
            self.url,
            {'email': 'ahmed@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('inactive', str(response.data).lower())

    def test_missing_email_and_phone_rejected(self):
        response = self.client.post(
            self.url,
            {'password': self.password},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_rate_limit_throttles_after_5_attempts(self):
        for i in range(5):
            res = self.client.post(
                self.url,
                {'email': 'ahmed@quickhire.pk', 'password': 'WrongPassword@99'},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, f"Attempt {i+1} should not throttle")

        # 6th attempt within 1 minute must be throttled with 429
        sixth_res = self.client.post(
            self.url,
            {'email': 'ahmed@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.assertEqual(sixth_res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class TokenRefreshTests(APITestCase):
    login_url = '/Client/login/'
    refresh_url = '/Client/token/refresh/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='refresh_user',
            email='refresh@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=self.user, phone_number='03005556677')
        login_res = self.client.post(
            self.login_url,
            {'email': 'refresh@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.refresh_token = login_res.data['refresh']

    def test_valid_refresh_returns_new_access_and_rotated_refresh(self):
        response = self.client.post(
            self.refresh_url,
            {'refresh': self.refresh_token},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertNotEqual(response.data['refresh'], self.refresh_token)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me_res = self.client.get('/Client/me/')
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)

    def test_old_rotated_refresh_token_is_blacklisted(self):
        first_res = self.client.post(
            self.refresh_url,
            {'refresh': self.refresh_token},
            format='json',
        )
        self.assertEqual(first_res.status_code, status.HTTP_200_OK)

        second_res = self.client.post(
            self.refresh_url,
            {'refresh': self.refresh_token},
            format='json',
        )
        self.assertEqual(second_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_refresh_token_rejected(self):
        response = self.client.post(
            self.refresh_url,
            {'refresh': 'not-a-valid-jwt-token'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class LogoutTests(APITestCase):
    login_url = '/Client/login/'
    logout_url = '/Client/logout/'
    refresh_url = '/Client/token/refresh/'

    def setUp(self):
        cache.clear()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='logout_user',
            email='logout@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=self.user, phone_number='03007778899')
        login_res = self.client.post(
            self.login_url,
            {'email': 'logout@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.access_token = login_res.data['access']
        self.refresh_token = login_res.data['refresh']

    def test_logout_blacklists_refresh_token(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.post(self.logout_url, {'refresh': self.refresh_token}, format='json')
        self.assertEqual(res.status_code, status.HTTP_205_RESET_CONTENT)

        ref_res = self.client.post(self.refresh_url, {'refresh': self.refresh_token}, format='json')
        self.assertEqual(ref_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_unauthenticated_rejected(self):
        res = self.client.post(self.logout_url, {'refresh': self.refresh_token}, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_missing_or_invalid_refresh_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        missing_res = self.client.post(self.logout_url, {}, format='json')
        self.assertEqual(missing_res.status_code, status.HTTP_400_BAD_REQUEST)

        invalid_res = self.client.post(self.logout_url, {'refresh': 'bad-token'}, format='json')
        self.assertEqual(invalid_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_logout_another_users_refresh_token(self):
        other_user = User.objects.create_user(
            username='other_logout_user',
            email='other_logout@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=other_user, phone_number='03008889900')
        other_login = self.client.post(
            self.login_url,
            {'email': 'other_logout@quickhire.pk', 'password': self.password},
            format='json',
        )
        other_refresh = other_login.data['refresh']

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.post(self.logout_url, {'refresh': other_refresh}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class MeTests(APITestCase):
    login_url = '/Client/login/'
    me_url = '/Client/me/'

    def setUp(self):
        cache.clear()
        self.temp_media = tempfile.mkdtemp()
        self.password = 'QuickHire@2026!'
        self.user = User.objects.create_user(
            username='me_user',
            email='me@quickhire.pk',
            password=self.password,
            first_name='Bilal',
            last_name='Tariq',
        )
        self.profile = ClientProfile.objects.create(
            user=self.user,
            phone_number='03001231234',
        )
        login_res = self.client.post(
            self.login_url,
            {'email': 'me@quickhire.pk', 'password': self.password},
            format='json',
        )
        self.access_token = login_res.data['access']

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_get_me_returns_own_profile(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.get(self.me_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['username'], 'me_user')
        self.assertEqual(res.data['email'], 'me@quickhire.pk')
        self.assertEqual(res.data['first_name'], 'Bilal')
        self.assertEqual(res.data['phone_number'], '03001231234')
        self.assertIsNone(res.data['worker_bio_id'])
        self.assertIsNone(res.data['worker_type'])

    def test_put_me_is_not_allowed(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.put(
            self.me_url,
            {
                'email': 'me@quickhire.pk',
                'first_name': 'Bilal',
                'last_name': 'Tariq',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_head_and_options_me_allowed(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        head_res = self.client.head(self.me_url)
        options_res = self.client.options(self.me_url)
        self.assertEqual(head_res.status_code, status.HTTP_200_OK)
        self.assertEqual(options_res.status_code, status.HTTP_200_OK)

    def test_patch_me_updates_fields_normalizes_phone_and_lowercases_email(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(
            self.me_url,
            {
                'first_name': 'Bilal Updated',
                'email': 'NEW_ME@QUICKHIRE.PK',
                'phone_number': '+92 300-9876543',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['first_name'], 'Bilal Updated')
        self.assertEqual(res.data['email'], 'new_me@quickhire.pk')
        self.assertEqual(res.data['phone_number'], '03009876543')

    def test_patch_me_blank_phone_sets_null(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(self.me_url, {'phone_number': ''}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsNone(res.data['phone_number'])
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_number)

    def test_patch_me_invalid_phone_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(self.me_url, {'phone_number': '04299999999'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone_number', res.data)

    def test_patch_me_ignores_read_only_fields(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(
            self.me_url,
            {'username': 'hacked_name', 'average_rating': '5.00'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['username'], 'me_user')
        self.assertEqual(res.data['average_rating'], '0.00')

    def test_patch_me_rejects_duplicate_email_from_another_user(self):
        other = User.objects.create_user(
            username='other_me',
            email='taken@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=other, phone_number='03004445555')

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(self.me_url, {'email': 'TAKEN@QUICKHIRE.PK'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', res.data)

    def test_patch_me_rejects_duplicate_phone_after_normalization(self):
        other = User.objects.create_user(
            username='other_phone_me',
            email='other_phone@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(user=other, phone_number='03004445555')

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
        res = self.client.patch(self.me_url, {'phone_number': '+92 300-4445555'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone_number', res.data)

    def test_patch_me_profile_picture_under_2mb_accepted(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
            img = make_test_image('update_small.png', size=(60, 60), fmt='PNG')
            res = self.client.patch(self.me_url, {'profile_picture': img}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertIsNotNone(res.data['profile_picture'])

    def test_patch_me_profile_picture_over_2mb_rejected(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
            big_img = make_test_image('update_large.bmp', size=(900, 900), fmt='BMP')
            res = self.client.patch(self.me_url, {'profile_picture': big_img}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('profile_picture', res.data)

    def test_get_me_unauthenticated_rejected(self):
        res = self.client.get(self.me_url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
