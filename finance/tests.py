from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Client.models import ClientProfile
from admin_panel.models import ServiceCategory
from hiring.models import ServiceRequest
from worker.models import WorkerBio
from . import services
from .models import Payment, Payout, WorkerDue


class PaymentListTests(APITestCase):
    url = '/finance/payments/'

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-fin',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='fin_client',
            email='fin_client@quickhire.pk',
            first_name='Sami',
            last_name='Ullah',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03101112233',
        )

        self.worker_user = User.objects.create_user(
            username='fin_worker',
            email='fin_worker@quickhire.pk',
            first_name='Fahad',
            last_name='Noor',
            password=self.password,
        )
        self.worker_cp = ClientProfile.objects.create(
            user=self.worker_user,
            phone_number='03102223344',
        )
        self.worker_bio = WorkerBio.objects.create(
            client_profile=self.worker_cp,
            category=self.cat_plumbing,
            cnic='35202-2121212-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.outsider_user = User.objects.create_user(
            username='fin_outsider',
            email='fin_outsider@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.outsider_user,
            phone_number='03103334455',
        )

        # Payment 1: client_user is client, worker_user is worker (cash, pending)
        req1 = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            assigned_worker=self.worker_bio,
            tier='freelancer',
            description='Fix sink',
            city='Lahore',
            area='DHA',
            address='House 10',
            scheduled_date=self.today,
            scheduled_time=time(11, 0),
            payment_method='cash',
            agreed_price=Decimal('1000.00'),
            status='completed',
        )
        self.pay1 = Payment.objects.create(
            service_request=req1,
            amount=Decimal('1000.00'),
            commission_rate=Decimal('15.00'),
            commission_amount=Decimal('150.00'),
            worker_earning=Decimal('850.00'),
            method='cash',
            status='pending',
        )

        # Payment 2: worker_user is client (online, paid)
        req2 = ServiceRequest.objects.create(
            client=self.worker_cp,
            category=self.cat_plumbing,
            assigned_worker=None,
            tier='pro',
            description='Fix tap',
            city='Lahore',
            area='Model Town',
            address='House 20',
            scheduled_date=self.today,
            scheduled_time=time(15, 0),
            payment_method='online',
            agreed_price=Decimal('1500.00'),
            status='completed',
        )
        self.pay2 = Payment.objects.create(
            service_request=req2,
            amount=Decimal('1500.00'),
            commission_rate=Decimal('0.00'),
            commission_amount=Decimal('0.00'),
            worker_earning=Decimal('0.00'),
            method='online',
            status='paid',
        )

    def test_client_and_worker_see_only_their_own_payments(self):
        # Client sees pay1 only
        self.client.force_authenticate(user=self.client_user)
        res_c = self.client.get(self.url)
        self.assertEqual(res_c.status_code, status.HTTP_200_OK)
        self.assertEqual([p['id'] for p in res_c.data], [self.pay1.id])

        # Worker is worker on pay1 and client on pay2 -> sees both
        self.client.force_authenticate(user=self.worker_user)
        res_w = self.client.get(self.url)
        self.assertEqual(res_w.status_code, status.HTTP_200_OK)
        self.assertEqual({p['id'] for p in res_w.data}, {self.pay1.id, self.pay2.id})

        # Outsider sees empty list
        self.client.force_authenticate(user=self.outsider_user)
        res_o = self.client.get(self.url)
        self.assertEqual(res_o.status_code, status.HTTP_200_OK)
        self.assertEqual(res_o.data, [])

    def test_role_status_and_method_filters(self):
        self.client.force_authenticate(user=self.worker_user)

        r_role_w = self.client.get(f'{self.url}?role=worker')
        self.assertEqual([p['id'] for p in r_role_w.data], [self.pay1.id])

        r_role_c = self.client.get(f'{self.url}?role=client')
        self.assertEqual([p['id'] for p in r_role_c.data], [self.pay2.id])

        r_status = self.client.get(f'{self.url}?status=paid')
        self.assertEqual([p['id'] for p in r_status.data], [self.pay2.id])

        r_method = self.client.get(f'{self.url}?method=cash')
        self.assertEqual([p['id'] for p in r_method.data], [self.pay1.id])

    def test_contact_masking_hides_phone_numbers_and_cnic(self):
        self.client.force_authenticate(user=self.client_user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = res.data[0]
        self.assertEqual(item['client_name'], 'Sami Ullah')
        self.assertEqual(item['worker_name'], 'Fahad Noor')
        raw = str(item)
        self.assertNotIn('03101112233', raw)
        self.assertNotIn('03102223344', raw)
        self.assertNotIn('35202-2121212-1', raw)
        self.assertNotIn('fin_client@quickhire.pk', raw)
        self.assertNotIn('fin_worker@quickhire.pk', raw)

    def test_unauthenticated_rejected(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_post_method_not_allowed(self):
        self.client.force_authenticate(user=self.client_user)
        res = self.client.post(self.url, {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


@override_settings(DEBUG=True)
class PayOnlineTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_ac = ServiceCategory.objects.create(
            name='AC Repair',
            slug='ac-pay-online',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='po_client',
            email='po_client@quickhire.pk',
            first_name='Ahsan',
            last_name='Javed',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03111112233',
        )

        self.other_user = User.objects.create_user(
            username='po_other',
            email='po_other@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.other_user,
            phone_number='03112223344',
        )

        # Freelancer
        self.free_user = User.objects.create_user(
            username='po_free',
            email='po_free@quickhire.pk',
            password=self.password,
        )
        free_cp = ClientProfile.objects.create(user=self.free_user, phone_number='03113334455')
        self.free_bio = WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat_ac,
            cnic='35202-2222221-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Team Member
        self.team_user = User.objects.create_user(
            username='po_team',
            email='po_team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(user=self.team_user, phone_number='03114445566')
        self.team_bio = WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat_ac,
            cnic='35202-2222222-2',
            age=31,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

    def _make_payment(self, *, worker, method='online', status_val='pending'):
        is_team = worker.worker_type == 'team'
        amount = Decimal('2500.00') if is_team else Decimal('2000.00')
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_ac,
            assigned_worker=worker,
            tier='pro' if is_team else 'freelancer',
            description='AC service',
            city='Lahore',
            area='DHA',
            address='House 1',
            scheduled_date=self.today,
            scheduled_time=time(13, 0),
            payment_method=method,
            agreed_price=amount,
            status='completed',
        )
        return Payment.objects.create(
            service_request=req,
            amount=amount,
            commission_rate=Decimal('0.00') if is_team else Decimal('15.00'),
            commission_amount=Decimal('0.00') if is_team else Decimal('300.00'),
            worker_earning=Decimal('0.00') if is_team else Decimal('1700.00'),
            method=method,
            status=status_val,
        )

    def test_client_pays_online_for_freelancer_creates_pending_payout_and_auto_ref(self):
        payment = self._make_payment(worker=self.free_bio, method='online')
        self.client.force_authenticate(user=self.client_user)

        res = self.client.post(f'/finance/payments/{payment.id}/pay-online/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'paid')
        self.assertIsNotNone(res.data['paid_at'])
        self.assertTrue(res.data['transaction_ref'].startswith(f'QH-{payment.id}-'))

        payouts = Payout.objects.filter(worker=self.free_bio)
        self.assertEqual(payouts.count(), 1)
        payout = payouts.first()
        self.assertEqual(payout.payout_type, 'freelancer_payout')
        self.assertEqual(payout.amount, Decimal('1700.00'))
        self.assertEqual(payout.status, 'pending')

    def test_client_pays_online_for_team_ignores_client_ref_and_creates_no_payout(self):
        payment = self._make_payment(worker=self.team_bio, method='online')
        self.client.force_authenticate(user=self.client_user)

        res = self.client.post(
            f'/finance/payments/{payment.id}/pay-online/',
            {'transaction_ref': '  JAZZCASH-998877  '},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['status'], 'paid')
        self.assertNotEqual(res.data['transaction_ref'], 'JAZZCASH-998877')
        self.assertTrue(res.data['transaction_ref'].startswith(f'QH-{payment.id}-'))
        self.assertEqual(Payout.objects.filter(worker=self.team_bio).count(), 0)

    @override_settings(DEBUG=False)
    def test_pay_online_rejected_when_debug_is_false(self):
        payment = self._make_payment(worker=self.free_bio, method='online')
        self.client.force_authenticate(user=self.client_user)

        res = self.client.post(f'/finance/payments/{payment.id}/pay-online/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(Payout.objects.count(), 0)

    def test_pay_online_rejected_for_cash_payment(self):
        payment = self._make_payment(worker=self.free_bio, method='cash')
        self.client.force_authenticate(user=self.client_user)

        res = self.client.post(f'/finance/payments/{payment.id}/pay-online/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Payout.objects.count(), 0)

    def test_pay_online_rejected_when_already_paid_or_disputed(self):
        self.client.force_authenticate(user=self.client_user)
        for bad_status in ['paid', 'disputed']:
            payment = self._make_payment(worker=self.free_bio, method='online', status_val=bad_status)
            res = self.client.post(f'/finance/payments/{payment.id}/pay-online/', {}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Payout.objects.count(), 0)

    def test_non_owner_worker_and_unauthenticated_rejected(self):
        payment = self._make_payment(worker=self.free_bio, method='online')
        url = f'/finance/payments/{payment.id}/pay-online/'

        self.assertEqual(self.client.post(url, {}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        for user in [self.free_user, self.other_user]:
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.post(url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_get_method_not_allowed(self):
        payment = self._make_payment(worker=self.free_bio, method='online')
        self.client.force_authenticate(user=self.client_user)
        res = self.client.get(f'/finance/payments/{payment.id}/pay-online/')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class CashProofAndDisputeTests(APITestCase):
    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_elec = ServiceCategory.objects.create(
            name='Electrician',
            slug='elec-cash',
            pro_fixed_price=Decimal('2500.00'),
            price_unit='flat',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='cash_client',
            email='cash_client@quickhire.pk',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03121112233',
        )

        self.outsider_user = User.objects.create_user(
            username='cash_outsider',
            email='cash_outsider@quickhire.pk',
            password=self.password,
        )
        ClientProfile.objects.create(
            user=self.outsider_user,
            phone_number='03122223344',
        )

        # Freelancer
        self.free_user = User.objects.create_user(
            username='cash_free',
            email='cash_free@quickhire.pk',
            password=self.password,
        )
        free_cp = ClientProfile.objects.create(user=self.free_user, phone_number='03123334455')
        self.free_bio = WorkerBio.objects.create(
            client_profile=free_cp,
            category=self.cat_elec,
            cnic='35202-3232321-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Team Member
        self.team_user = User.objects.create_user(
            username='cash_team',
            email='cash_team@quickhire.pk',
            password=self.password,
        )
        team_cp = ClientProfile.objects.create(user=self.team_user, phone_number='03124445566')
        self.team_bio = WorkerBio.objects.create(
            client_profile=team_cp,
            category=self.cat_elec,
            cnic='35202-3232322-2',
            age=30,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

    def _make_payment(self, *, worker, method='cash', status_val='pending'):
        is_team = worker.worker_type == 'team'
        amount = Decimal('2500.00') if is_team else Decimal('1000.00')
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_elec,
            assigned_worker=worker,
            tier='pro' if is_team else 'freelancer',
            description='Wiring repair',
            city='Lahore',
            area='Gulberg',
            address='House 15',
            scheduled_date=self.today,
            scheduled_time=time(16, 0),
            payment_method=method,
            agreed_price=amount,
            status='completed',
        )
        return Payment.objects.create(
            service_request=req,
            amount=amount,
            commission_rate=Decimal('0.00') if is_team else Decimal('15.00'),
            commission_amount=Decimal('0.00') if is_team else Decimal('150.00'),
            worker_earning=Decimal('0.00') if is_team else Decimal('850.00'),
            method=method,
            status=status_val,
        )

    def test_freelancer_cash_two_party_confirmation_creates_15_percent_due(self):
        payment = self._make_payment(worker=self.free_bio, method='cash')

        # Step 1: Worker confirms cash collected -> still pending, no due yet
        self.client.force_authenticate(user=self.free_user)
        r_w = self.client.post(f'/finance/payments/{payment.id}/worker-confirm-cash/', format='json')
        self.assertEqual(r_w.status_code, status.HTTP_200_OK)
        self.assertTrue(r_w.data['worker_cash_confirmed'])
        self.assertFalse(r_w.data['client_cash_confirmed'])
        self.assertEqual(r_w.data['status'], 'pending')
        self.assertIsNone(r_w.data['paid_at'])
        self.assertFalse(WorkerDue.objects.filter(payment=payment).exists())

        # Step 2: Client confirms cash paid -> paid + 15% WorkerDue created
        self.client.force_authenticate(user=self.client_user)
        r_c = self.client.post(f'/finance/payments/{payment.id}/client-confirm-cash/', format='json')
        self.assertEqual(r_c.status_code, status.HTTP_200_OK)
        self.assertTrue(r_c.data['worker_cash_confirmed'])
        self.assertTrue(r_c.data['client_cash_confirmed'])
        self.assertEqual(r_c.data['status'], 'paid')
        self.assertIsNotNone(r_c.data['paid_at'])

        due = WorkerDue.objects.get(payment=payment)
        self.assertEqual(due.worker_id, self.free_bio.id)
        self.assertEqual(due.due_type, 'freelancer_commission')
        self.assertEqual(due.amount_due, Decimal('150.00'))
        self.assertEqual(due.status, 'unpaid')

    def test_team_cash_two_party_confirmation_in_reverse_order_creates_100_percent_due(self):
        payment = self._make_payment(worker=self.team_bio, method='cash')

        # Client confirms FIRST
        self.client.force_authenticate(user=self.client_user)
        r_c = self.client.post(f'/finance/payments/{payment.id}/client-confirm-cash/', format='json')
        self.assertEqual(r_c.status_code, status.HTTP_200_OK)
        self.assertTrue(r_c.data['client_cash_confirmed'])
        self.assertEqual(r_c.data['status'], 'pending')
        self.assertFalse(WorkerDue.objects.filter(payment=payment).exists())

        # Team Member confirms SECOND -> paid + 100% WorkerDue
        self.client.force_authenticate(user=self.team_user)
        r_w = self.client.post(f'/finance/payments/{payment.id}/worker-confirm-cash/', format='json')
        self.assertEqual(r_w.status_code, status.HTTP_200_OK)
        self.assertEqual(r_w.data['status'], 'paid')

        due = WorkerDue.objects.get(payment=payment)
        self.assertEqual(due.worker_id, self.team_bio.id)
        self.assertEqual(due.due_type, 'team_full_cash')
        self.assertEqual(due.amount_due, Decimal('2500.00'))
        self.assertEqual(due.status, 'unpaid')

    def test_duplicate_confirmation_and_online_method_rejected(self):
        cash_pay = self._make_payment(worker=self.free_bio, method='cash')
        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(
            self.client.post(f'/finance/payments/{cash_pay.id}/worker-confirm-cash/', format='json').status_code,
            status.HTTP_200_OK,
        )
        # Worker confirming twice -> 400
        self.assertEqual(
            self.client.post(f'/finance/payments/{cash_pay.id}/worker-confirm-cash/', format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Online payment rejected for both endpoints
        online_pay = self._make_payment(worker=self.free_bio, method='online')
        self.assertEqual(
            self.client.post(f'/finance/payments/{online_pay.id}/worker-confirm-cash/', format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(
            self.client.post(f'/finance/payments/{online_pay.id}/client-confirm-cash/', format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Client double confirm on pending payment
        cash_pay2 = self._make_payment(worker=self.free_bio, method='cash')
        self.assertEqual(
            self.client.post(f'/finance/payments/{cash_pay2.id}/client-confirm-cash/', format='json').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(f'/finance/payments/{cash_pay2.id}/client-confirm-cash/', format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_cash_confirm_access_control(self):
        payment = self._make_payment(worker=self.free_bio, method='cash')
        w_url = f'/finance/payments/{payment.id}/worker-confirm-cash/'
        c_url = f'/finance/payments/{payment.id}/client-confirm-cash/'

        self.assertEqual(self.client.post(w_url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(c_url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        # Client cannot call worker-confirm-cash
        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(self.client.post(w_url, format='json').status_code, status.HTTP_403_FORBIDDEN)

        # Worker cannot call client-confirm-cash
        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(self.client.post(c_url, format='json').status_code, status.HTTP_403_FORBIDDEN)

        # Outsider blocked on both
        self.client.force_authenticate(user=self.outsider_user)
        self.assertEqual(self.client.post(w_url, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post(c_url, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_client_or_worker_can_dispute_pending_cash_payment(self):
        p1 = self._make_payment(worker=self.free_bio, method='cash')
        self.client.force_authenticate(user=self.client_user)
        r1 = self.client.post(f'/finance/payments/{p1.id}/dispute/', format='json')
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertEqual(r1.data['status'], 'disputed')
        self.assertFalse(WorkerDue.objects.filter(payment=p1).exists())

        # Once disputed, confirmations are blocked
        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(
            self.client.post(f'/finance/payments/{p1.id}/worker-confirm-cash/', format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Worker can also dispute a pending cash payment
        p2 = self._make_payment(worker=self.free_bio, method='cash')
        r2 = self.client.post(f'/finance/payments/{p2.id}/dispute/', format='json')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertEqual(r2.data['status'], 'disputed')

    def test_dispute_rejected_for_online_paid_or_already_disputed(self):
        self.client.force_authenticate(user=self.client_user)
        for method, st in [('online', 'pending'), ('cash', 'paid'), ('cash', 'disputed')]:
            p = self._make_payment(worker=self.free_bio, method=method, status_val=st)
            res = self.client.post(f'/finance/payments/{p.id}/dispute/', format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_dispute_access_control(self):
        p = self._make_payment(worker=self.free_bio, method='cash')
        url = f'/finance/payments/{p.id}/dispute/'

        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.outsider_user)
        self.assertEqual(self.client.post(url, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_get_method_not_allowed_on_cash_and_dispute_endpoints(self):
        p = self._make_payment(worker=self.free_bio, method='cash')
        self.client.force_authenticate(user=self.free_user)
        self.assertEqual(
            self.client.get(f'/finance/payments/{p.id}/worker-confirm-cash/').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(
            self.client.get(f'/finance/payments/{p.id}/client-confirm-cash/').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.client.get(f'/finance/payments/{p.id}/dispute/').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )


class MyDuesAndPayoutsTests(APITestCase):
    dues_url = '/finance/my-dues/'
    payouts_url = '/finance/my-payouts/'

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-dues',
            pro_fixed_price=Decimal('1500.00'),
            price_unit='hour',
            is_active=True,
        )

        # Plain client (no WorkerBio)
        self.client_user = User.objects.create_user(
            username='dp_client',
            email='dp_client@quickhire.pk',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03131112233',
        )

        # Worker 1 (Freelancer)
        self.w1_user = User.objects.create_user(
            username='dp_worker1',
            email='dp_worker1@quickhire.pk',
            password=self.password,
        )
        w1_cp = ClientProfile.objects.create(user=self.w1_user, phone_number='03132223344')
        self.w1_bio = WorkerBio.objects.create(
            client_profile=w1_cp,
            category=self.cat_plumbing,
            cnic='35202-4242421-1',
            age=28,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        # Worker 2 (Team Member)
        self.w2_user = User.objects.create_user(
            username='dp_worker2',
            email='dp_worker2@quickhire.pk',
            password=self.password,
        )
        w2_cp = ClientProfile.objects.create(user=self.w2_user, phone_number='03133334455')
        self.w2_bio = WorkerBio.objects.create(
            client_profile=w2_cp,
            category=self.cat_plumbing,
            cnic='35202-4242422-2',
            age=32,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

        # Helper payments & dues
        p1 = self._make_paid_payment(self.w1_bio, Decimal('1000.00'))
        p2 = self._make_paid_payment(self.w1_bio, Decimal('2000.00'))
        p3 = self._make_paid_payment(self.w2_bio, Decimal('1500.00'))

        self.due_w1_unpaid = WorkerDue.objects.create(
            payment=p1,
            worker=self.w1_bio,
            amount_due=Decimal('150.00'),
            due_type='freelancer_commission',
            status='unpaid',
        )
        self.due_w1_settled = WorkerDue.objects.create(
            payment=p2,
            worker=self.w1_bio,
            amount_due=Decimal('300.00'),
            due_type='freelancer_commission',
            status='settled',
            settled_at=timezone.now(),
        )
        self.due_w2 = WorkerDue.objects.create(
            payment=p3,
            worker=self.w2_bio,
            amount_due=Decimal('1500.00'),
            due_type='team_full_cash',
            status='unpaid',
        )

        # Payouts
        self.payout_w1_pending = Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('850.00'),
            status='pending',
        )
        self.payout_w1_paid = Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('1700.00'),
            status='paid',
            paid_at=timezone.now(),
        )
        self.payout_w2_salary = Payout.objects.create(
            worker=self.w2_bio,
            payout_type='monthly_salary',
            amount=Decimal('45000.00'),
            period_month='2026-12',
            status='paid',
            paid_at=timezone.now(),
        )

    def _make_paid_payment(self, worker, amount):
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            assigned_worker=worker,
            tier='freelancer',
            description='Pipe repair',
            city='Lahore',
            area='DHA',
            address='House 1',
            scheduled_date=self.today,
            scheduled_time=time(11, 0),
            payment_method='cash',
            agreed_price=amount,
            status='completed',
        )
        return Payment.objects.create(
            service_request=req,
            amount=amount,
            commission_rate=Decimal('15.00'),
            commission_amount=(amount * Decimal('0.15')),
            worker_earning=(amount * Decimal('0.85')),
            method='cash',
            status='paid',
        )

    def test_worker_sees_only_own_dues_with_status_and_type_filters(self):
        self.client.force_authenticate(user=self.w1_user)

        res_all = self.client.get(self.dues_url)
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {d['id'] for d in res_all.data},
            {self.due_w1_unpaid.id, self.due_w1_settled.id},
        )

        res_unpaid = self.client.get(f'{self.dues_url}?status=unpaid')
        self.assertEqual([d['id'] for d in res_unpaid.data], [self.due_w1_unpaid.id])

        res_type = self.client.get(f'{self.dues_url}?due_type=team_full_cash')
        self.assertEqual(res_type.data, [])

        self.client.force_authenticate(user=self.w2_user)
        res_w2 = self.client.get(self.dues_url)
        self.assertEqual([d['id'] for d in res_w2.data], [self.due_w2.id])

    def test_worker_sees_only_own_payouts_with_status_and_type_filters(self):
        self.client.force_authenticate(user=self.w1_user)

        res_all = self.client.get(self.payouts_url)
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {p['id'] for p in res_all.data},
            {self.payout_w1_pending.id, self.payout_w1_paid.id},
        )

        res_pending = self.client.get(f'{self.payouts_url}?status=pending')
        self.assertEqual([p['id'] for p in res_pending.data], [self.payout_w1_pending.id])

        res_salary = self.client.get(f'{self.payouts_url}?payout_type=monthly_salary')
        self.assertEqual(res_salary.data, [])

        self.client.force_authenticate(user=self.w2_user)
        res_w2 = self.client.get(self.payouts_url)
        self.assertEqual([p['id'] for p in res_w2.data], [self.payout_w2_salary.id])
        self.assertEqual(res_w2.data[0]['period_month'], '2026-12')

    def test_plain_client_and_unauthenticated_rejected(self):
        self.assertEqual(self.client.get(self.dues_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(self.payouts_url).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.client_user)
        self.assertEqual(self.client.get(self.dues_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(self.payouts_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_post_method_not_allowed(self):
        self.client.force_authenticate(user=self.w1_user)
        self.assertEqual(self.client.post(self.dues_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.post(self.payouts_url, {}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_response_fields_clean_and_no_pii_leaked(self):
        self.client.force_authenticate(user=self.w1_user)
        res_dues = self.client.get(self.dues_url)
        res_payouts = self.client.get(self.payouts_url)

        self.assertEqual(
            set(res_dues.data[0].keys()),
            {'id', 'payment', 'service_request', 'amount_due', 'due_type', 'status', 'settled_at', 'created_at'},
        )
        self.assertEqual(
            set(res_payouts.data[0].keys()),
            {'id', 'payout_type', 'amount', 'period_month', 'status', 'paid_at', 'created_at'},
        )
        raw = str(res_dues.data) + str(res_payouts.data)
        self.assertNotIn('03132223344', raw)
        self.assertNotIn('35202-4242421-1', raw)
        self.assertNotIn('dp_worker1@quickhire.pk', raw)


class FinanceAuditFixesTests(APITestCase):
    """Tests for stale cash flagging, Payout salary uniqueness, and commission_rate-based WorkerDue."""

    def setUp(self):
        self.password = 'Str0ngPass!99'
        self.today = timezone.localdate()

        self.cat_plumbing = ServiceCategory.objects.create(
            name='Plumbing',
            slug='plumbing-audit',
            pro_fixed_price=Decimal('2000.00'),
            price_unit='flat',
            is_active=True,
        )

        self.client_user = User.objects.create_user(
            username='aud_client',
            email='aud_client@quickhire.pk',
            password=self.password,
        )
        self.client_cp = ClientProfile.objects.create(
            user=self.client_user,
            phone_number='03141112233',
        )

        self.w1_user = User.objects.create_user(
            username='aud_worker1',
            email='aud_worker1@quickhire.pk',
            password=self.password,
        )
        w1_cp = ClientProfile.objects.create(user=self.w1_user, phone_number='03142223344')
        self.w1_bio = WorkerBio.objects.create(
            client_profile=w1_cp,
            category=self.cat_plumbing,
            cnic='35202-5252521-1',
            age=29,
            city='Lahore',
            worker_type='freelancer',
            verification_status='approved',
            is_verified=True,
        )

        self.w2_user = User.objects.create_user(
            username='aud_worker2',
            email='aud_worker2@quickhire.pk',
            password=self.password,
        )
        w2_cp = ClientProfile.objects.create(user=self.w2_user, phone_number='03143334455')
        self.w2_bio = WorkerBio.objects.create(
            client_profile=w2_cp,
            category=self.cat_plumbing,
            cnic='35202-5252522-2',
            age=31,
            city='Lahore',
            worker_type='team',
            verification_status='approved',
            is_verified=True,
        )

    def _make_payment(
        self,
        *,
        worker,
        method='cash',
        status_val='pending',
        commission_rate='15.00',
        amount='1000.00',
        worker_confirmed=False,
        client_confirmed=False,
        age_hours=0,
    ):
        amt = Decimal(amount)
        rate = Decimal(commission_rate)
        comm = (amt * rate / Decimal('100')).quantize(Decimal('0.01'))
        earning = (amt - comm) if rate > 0 else Decimal('0.00')
        req = ServiceRequest.objects.create(
            client=self.client_cp,
            category=self.cat_plumbing,
            assigned_worker=worker,
            tier='pro' if rate == 0 else 'freelancer',
            description='Repair work',
            city='Lahore',
            area='DHA',
            address='House 5',
            scheduled_date=self.today,
            scheduled_time=time(12, 0),
            payment_method=method,
            agreed_price=amt,
            status='completed',
        )
        payment = Payment.objects.create(
            service_request=req,
            amount=amt,
            commission_rate=rate,
            commission_amount=comm,
            worker_earning=earning,
            method=method,
            status=status_val,
            worker_cash_confirmed=worker_confirmed,
            client_cash_confirmed=client_confirmed,
        )
        if age_hours:
            Payment.objects.filter(pk=payment.pk).update(
                updated_at=timezone.now() - timedelta(hours=age_hours)
            )
            payment.refresh_from_db()
        return payment

    def test_flag_stale_cash_payments_flags_only_stale_one_side_confirmed(self):
        stale_worker_only = self._make_payment(
            worker=self.w1_bio, worker_confirmed=True, client_confirmed=False, age_hours=25
        )
        stale_client_only = self._make_payment(
            worker=self.w1_bio, worker_confirmed=False, client_confirmed=True, age_hours=30
        )
        fresh_one_side = self._make_payment(
            worker=self.w1_bio, worker_confirmed=True, client_confirmed=False, age_hours=5
        )
        stale_unconfirmed = self._make_payment(
            worker=self.w1_bio, worker_confirmed=False, client_confirmed=False, age_hours=48
        )
        stale_paid = self._make_payment(
            worker=self.w1_bio,
            status_val='paid',
            worker_confirmed=True,
            client_confirmed=True,
            age_hours=48,
        )
        stale_online = self._make_payment(
            worker=self.w1_bio,
            method='online',
            worker_confirmed=True,
            client_confirmed=False,
            age_hours=48,
        )

        flagged_count = services.flag_stale_cash_payments(hours=24)
        self.assertEqual(flagged_count, 2)

        for p in [stale_worker_only, stale_client_only]:
            p.refresh_from_db()
            self.assertEqual(p.status, 'disputed')

        for p, expected in [
            (fresh_one_side, 'pending'),
            (stale_unconfirmed, 'pending'),
            (stale_paid, 'paid'),
            (stale_online, 'pending'),
        ]:
            p.refresh_from_db()
            self.assertEqual(p.status, expected)

    def test_flag_stale_cash_payments_rejects_negative_hours(self):
        with self.assertRaises(ValueError):
            services.flag_stale_cash_payments(hours=-1)

    def test_payout_monthly_salary_unique_per_worker_and_month_without_affecting_freelancers(self):
        Payout.objects.create(
            worker=self.w2_bio,
            payout_type='monthly_salary',
            amount=Decimal('45000.00'),
            period_month='2026-12',
        )

        # Duplicate monthly_salary for same worker & same month -> IntegrityError
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Payout.objects.create(
                    worker=self.w2_bio,
                    payout_type='monthly_salary',
                    amount=Decimal('45000.00'),
                    period_month='2026-12',
                )

        # Different month for same worker -> allowed
        Payout.objects.create(
            worker=self.w2_bio,
            payout_type='monthly_salary',
            amount=Decimal('45000.00'),
            period_month='2027-01',
        )

        # Different worker for same month -> allowed
        Payout.objects.create(
            worker=self.w1_bio,
            payout_type='monthly_salary',
            amount=Decimal('40000.00'),
            period_month='2026-12',
        )

        # Multiple freelancer_payouts for same worker (same/null period_month) -> allowed
        Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('850.00'),
            period_month=None,
        )
        Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('1200.00'),
            period_month=None,
        )
        Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('900.00'),
            period_month='2026-12',
        )
        Payout.objects.create(
            worker=self.w1_bio,
            payout_type='freelancer_payout',
            amount=Decimal('950.00'),
            period_month='2026-12',
        )
        self.assertEqual(Payout.objects.filter(worker=self.w1_bio, payout_type='freelancer_payout').count(), 4)

    def test_worker_due_type_decided_by_commission_rate_not_current_worker_type(self):
        # Case A: Job had 15% commission (freelancer), but worker was later promoted to 'team'
        p_freelancer_job = self._make_payment(
            worker=self.w1_bio,
            commission_rate='15.00',
            amount='1000.00',
        )
        self.w1_bio.worker_type = 'team'
        self.w1_bio.save(update_fields=['worker_type'])

        services.worker_confirm_cash(payment=p_freelancer_job)
        services.client_confirm_cash(payment=p_freelancer_job)
        due_a = WorkerDue.objects.get(payment=p_freelancer_job)
        self.assertEqual(due_a.due_type, 'freelancer_commission')
        self.assertEqual(due_a.amount_due, Decimal('150.00'))

        # Case B: Job had 0% commission (team), but worker was later switched to 'freelancer'
        p_team_job = self._make_payment(
            worker=self.w2_bio,
            commission_rate='0.00',
            amount='2000.00',
        )
        self.w2_bio.worker_type = 'freelancer'
        self.w2_bio.save(update_fields=['worker_type'])

        services.worker_confirm_cash(payment=p_team_job)
        services.client_confirm_cash(payment=p_team_job)
        due_b = WorkerDue.objects.get(payment=p_team_job)
        self.assertEqual(due_b.due_type, 'team_full_cash')
        self.assertEqual(due_b.amount_due, Decimal('2000.00'))
