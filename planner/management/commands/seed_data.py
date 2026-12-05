from datetime import timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from planner.models import Profile, Zone, Event, Shift, Announcement, AuditLog


class Command(BaseCommand):
    help = 'Seeds synthetic data for VolunteerConnect (SRS 10)'

    def handle(self, *args, **kwargs):
        users_spec = [
            ('org1', 'pass1234', 'ORG-001', 'ORGANIZER', True),
            ('lead1', 'pass1234', 'ZLD-001', 'ZONE_LEAD', True),
            ('vol1', 'pass1234', 'VOL-001', 'VOLUNTEER', True),
            ('vol2', 'pass1234', 'VOL-002', 'VOLUNTEER', True),
            ('pending_vol', 'pass1234', 'VOL-003', 'VOLUNTEER', False),
        ]

        created_users = {}
        for username, pwd, code, role, approved in users_spec:
            user, created = User.objects.get_or_create(username=username)
            if created:
                user.set_password(pwd)
                user.save()
            Profile.objects.get_or_create(
                user=user,
                defaults={'member_code': code, 'role': role, 'is_approved': approved},
            )
            created_users[username] = user

        z1, _ = Zone.objects.get_or_create(
            zone_code='ZN-01', defaults={'name': 'Main Entrance Gate', 'lead': created_users['lead1']}
        )
        z2, _ = Zone.objects.get_or_create(
            zone_code='ZN-02', defaults={'name': 'First Aid & Medical Desk', 'lead': created_users['lead1']}
        )
        z3, _ = Zone.objects.get_or_create(
            zone_code='ZN-03', defaults={'name': 'Stage & Audio Ops', 'lead': created_users['lead1']}
        )

        base_day = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
        evt, _ = Event.objects.get_or_create(
            event_code='EVT-01',
            defaults={'title': 'Annual Tech & Community Fest', 'event_date': base_day.date(), 'status': 'LIVE'},
        )

        shifts_spec = [
            ('SHF-01', z1, 'Morning Gate Check-In', 0, 3, 2),
            ('SHF-02', z2, 'Medical Standby (Clashes w/ SHF-01)', 1, 4, 3),
            ('SHF-03', z3, 'Stage Setup & Mic Check', 3, 6, 4),
            ('SHF-04', z1, 'Afternoon Crowd Control', 5, 8, 2),
        ]
        for code, zone, title, start_h, end_h, cap in shifts_spec:
            Shift.objects.get_or_create(
                shift_code=code,
                defaults={
                    'event': evt,
                    'zone': zone,
                    'title': title,
                    'start_time': base_day + timedelta(hours=start_h),
                    'end_time': base_day + timedelta(hours=end_h),
                    'capacity': cap,
                },
            )

        if not Announcement.objects.exists():
            Announcement.objects.create(
                event=evt,
                message='Welcome! Please check shift timings carefully to avoid time clashes.',
                created_by=created_users['org1'],
            )
            AuditLog.objects.create(
                actor=created_users['org1'],
                action='SEED_INIT',
                target='EVT-01',
                old_state='-',
                new_state='Initial event & 4 shifts published',
                result='ACCEPTED',
            )

        self.stdout.write(self.style.SUCCESS('Seed data loaded! Users: org1, lead1, vol1, vol2, pending_vol (pass: pass1234)'))