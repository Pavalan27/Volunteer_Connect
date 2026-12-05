from datetime import timedelta
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone
from .models import Profile, Zone, Event, Shift, Signup, Attendance, AuditLog


class VolunteerConnectTests(TestCase):
    def setUp(self):
        self.org = User.objects.create_user(username='org', password='pwd')
        Profile.objects.create(user=self.org, member_code='ORG-1', role='ORGANIZER', is_approved=True)

        self.lead = User.objects.create_user(username='lead', password='pwd')
        Profile.objects.create(user=self.lead, member_code='ZLD-1', role='ZONE_LEAD', is_approved=True)

        self.vol1 = User.objects.create_user(username='v1', password='pwd')
        Profile.objects.create(user=self.vol1, member_code='VOL-1', role='VOLUNTEER', is_approved=True)

        self.vol2 = User.objects.create_user(username='v2', password='pwd')
        Profile.objects.create(user=self.vol2, member_code='VOL-2', role='VOLUNTEER', is_approved=True)

        self.unapproved = User.objects.create_user(username='pending', password='pwd')
        Profile.objects.create(user=self.unapproved, member_code='VOL-3', role='VOLUNTEER', is_approved=False)

        self.zone = Zone.objects.create(zone_code='ZN-1', name='Gate A', lead=self.lead)
        self.zone2 = Zone.objects.create(zone_code='ZN-2', name='Medical', lead=self.lead)
        base = timezone.now() + timedelta(days=1)
        self.event = Event.objects.create(event_code='EVT-1', title='Test Fest', event_date=base.date(), status='LIVE')

        self.sh1 = Shift.objects.create(
            shift_code='SHF-1', event=self.event, zone=self.zone, title='Morning Gate',
            start_time=base, end_time=base + timedelta(hours=3), capacity=1
        )
        self.sh_clash = Shift.objects.create(
            shift_code='SHF-2', event=self.event, zone=self.zone2, title='Clashing Shift',
            start_time=base + timedelta(hours=1), end_time=base + timedelta(hours=4), capacity=3
        )
        self.sh_later = Shift.objects.create(
            shift_code='SHF-3', event=self.event, zone=self.zone2, title='Evening Shift',
            start_time=base + timedelta(hours=4), end_time=base + timedelta(hours=6), capacity=2
        )
        self.client = Client()

    def test_01_anonymous_redirects_to_login(self):
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 302)

    def test_02_valid_login(self):
        self.assertTrue(self.client.login(username='v1', password='pwd'))
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)

    def test_03_invalid_login_shows_error(self):
        res = self.client.post(reverse('login'), {'username': 'v1', 'password': 'wrong'})
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Invalid username or password')

    def test_04_unapproved_volunteer_blocked_403(self):
        self.client.login(username='pending', password='pwd')
        res = self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.assertEqual(res.status_code, 403)

    def test_05_volunteer_signup_success_and_audit_created(self):
        self.client.login(username='v1', password='pwd')
        res = self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(Signup.objects.filter(shift=self.sh1, status='CONFIRMED').count(), 1)
        self.assertTrue(AuditLog.objects.filter(action='SIGNUP_CREATE', result='ACCEPTED').exists())

    def test_06_duplicate_signup_rejected(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh_later.id]))
        self.client.post(reverse('signup_shift', args=[self.sh_later.id]))
        self.assertEqual(Signup.objects.filter(volunteer=self.vol1, shift=self.sh_later, status='CONFIRMED').count(), 1)
        self.assertTrue(AuditLog.objects.filter(result='REJECTED', reason='Duplicate signup').exists())

    def test_07_overlapping_shift_rejected(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.client.post(reverse('signup_shift', args=[self.sh_clash.id]))
        self.assertFalse(Signup.objects.filter(volunteer=self.vol1, shift=self.sh_clash, status='CONFIRMED').exists())
        self.assertTrue(AuditLog.objects.filter(result='REJECTED', reason__icontains='Clashes').exists())

    def test_08_non_overlapping_shift_allowed(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.client.post(reverse('signup_shift', args=[self.sh_later.id]))
        self.assertEqual(Signup.objects.filter(volunteer=self.vol1, status='CONFIRMED').count(), 2)

    def test_09_capacity_full_blocks_second_volunteer(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.client.logout()

        self.client.login(username='v2', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.assertEqual(Signup.objects.filter(shift=self.sh1, status='CONFIRMED').count(), 1)
        self.assertTrue(AuditLog.objects.filter(result='REJECTED', reason='Capacity full').exists())

    def test_10_withdraw_frees_seat_for_other_volunteer(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.client.post(reverse('withdraw_shift', args=[self.sh1.id]))
        self.client.logout()

        self.client.login(username='v2', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.assertTrue(Signup.objects.filter(volunteer=self.vol2, shift=self.sh1, status='CONFIRMED').exists())

    def test_11_rejoin_after_withdraw_works(self):
        self.client.login(username='v1', password='pwd')
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.client.post(reverse('withdraw_shift', args=[self.sh1.id]))
        self.client.post(reverse('signup_shift', args=[self.sh1.id]))
        self.assertEqual(Signup.objects.filter(volunteer=self.vol1, shift=self.sh1, status='CONFIRMED').count(), 1)

    def test_12_volunteer_cannot_update_capacity_403(self):
        self.client.login(username='v1', password='pwd')
        res = self.client.post(reverse('update_capacity', args=[self.sh1.id]), {'capacity': 10})
        self.assertEqual(res.status_code, 403)

    def test_13_zone_lead_cannot_update_capacity_403(self):
        self.client.login(username='lead', password='pwd')
        res = self.client.post(reverse('update_capacity', args=[self.sh1.id]), {'capacity': 10})
        self.assertEqual(res.status_code, 403)

    def test_14_organizer_reduces_capacity_preserves_audit_and_overbooks(self):
        Signup.objects.create(volunteer=self.vol1, shift=self.sh_later, status='CONFIRMED')
        Signup.objects.create(volunteer=self.vol2, shift=self.sh_later, status='CONFIRMED')
        self.client.login(username='org', password='pwd')
        res = self.client.post(reverse('update_capacity', args=[self.sh_later.id]), {'capacity': 1})
        self.assertEqual(res.status_code, 302)
        self.sh_later.refresh_from_db()
        self.assertEqual(self.sh_later.capacity, 1)
        self.assertTrue(self.sh_later.is_overbooked)
        self.assertEqual(self.sh_later.confirmed_count, 2)
        self.assertTrue(AuditLog.objects.filter(action='CAPACITY_UPDATE', result='ACCEPTED').exists())

    def test_15_zone_lead_can_mark_attendance_and_volunteer_blocked(self):
        signup = Signup.objects.create(volunteer=self.vol1, shift=self.sh1, status='CONFIRMED')
        self.client.login(username='v1', password='pwd')
        res_vol = self.client.post(reverse('mark_attendance', args=[signup.id]), {'status': 'PRESENT'})
        self.assertEqual(res_vol.status_code, 403)

        self.client.login(username='lead', password='pwd')
        res_lead = self.client.post(reverse('mark_attendance', args=[signup.id]), {'status': 'PRESENT'})
        self.assertEqual(res_lead.status_code, 302)
        self.assertEqual(Attendance.objects.get(signup=signup).status, 'PRESENT')

    def test_16_server_side_search_and_zone_filter(self):
        self.client.login(username='v1', password='pwd')
        res = self.client.get(reverse('dashboard'), {'q': 'Morning', 'zone': 'ZN-1'})
        self.assertContains(res, 'SHF-1')
        self.assertNotContains(res, 'SHF-2')

    def test_17_live_status_api_returns_json(self):
        self.client.login(username='v1', password='pwd')
        res = self.client.get(reverse('live_status_api'))
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('server_time', data)
        self.assertEqual(len(data['shifts']), 3)