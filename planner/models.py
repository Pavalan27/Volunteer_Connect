from django.db import models
from django.db.models import Q
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError


class Profile(models.Model):
    ROLE_CHOICES = [
        ('VOLUNTEER', 'Volunteer'),
        ('ZONE_LEAD', 'Zone Lead'),
        ('ORGANIZER', 'Organizer'),
        ('ADMIN', 'Administrator'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    member_code = models.CharField(max_length=20, unique=True)  # e.g., VOL-001
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='VOLUNTEER')
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.member_code} - {self.user.username} ({self.role})"


class Zone(models.Model):
    zone_code = models.CharField(max_length=20, unique=True)  # e.g., ZN-01
    name = models.CharField(max_length=100)
    lead = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='led_zones'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.zone_code}: {self.name}"


class Event(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('LIVE', 'Live'),
        ('CLOSED', 'Closed'),
    ]

    event_code = models.CharField(max_length=20, unique=True)  # e.g., EVT-01
    title = models.CharField(max_length=150)
    event_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='LIVE')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_code} - {self.title}"


class Shift(models.Model):
    shift_code = models.CharField(max_length=20, unique=True)  # e.g., SHF-01
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='shifts')
    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name='shifts')
    title = models.CharField(max_length=150)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    capacity = models.PositiveIntegerField(default=5)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError("End time must be after start time.")
        if self.capacity < 1:
            raise ValidationError("Capacity must be at least 1.")

    @property
    def confirmed_count(self):
        return self.signups.filter(status='CONFIRMED').count()

    @property
    def vacancies(self):
        return max(0, self.capacity - self.confirmed_count)

    @property
    def is_overbooked(self):
        return self.confirmed_count > self.capacity

    @property
    def fill_percentage(self):
        if self.capacity <= 0:
            return 100
        return min(100, int((self.confirmed_count / self.capacity) * 100))

    def __str__(self):
        return f"{self.shift_code} - {self.title} ({self.confirmed_count}/{self.capacity})"


class Signup(models.Model):
    STATUS_CHOICES = [
        ('CONFIRMED', 'Confirmed'),
        ('WITHDRAWN', 'Withdrawn'),
    ]

    volunteer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='signups')
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name='signups')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='CONFIRMED')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # DB-level lock: Ore volunteer ore shift-la 2 times CONFIRMED aaga mudiyadhu
        constraints = [
            models.UniqueConstraint(
                fields=['volunteer', 'shift'],
                condition=Q(status='CONFIRMED'),
                name='unique_confirmed_signup'
            )
        ]

    def __str__(self):
        return f"{self.volunteer.username} -> {self.shift.shift_code} [{self.status}]"


class Attendance(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
    ]

    signup = models.OneToOneField(Signup, on_delete=models.CASCADE, related_name='attendance')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING')
    marked_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='marked_attendances'
    )
    marked_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.signup.volunteer.username} ({self.signup.shift.shift_code}): {self.status}"


class Announcement(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='announcements')
    message = models.CharField(max_length=300)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"[{self.event.event_code}] {self.message[:40]}"


class AuditLog(models.Model):
    RESULT_CHOICES = [
        ('ACCEPTED', 'Accepted'),
        ('REJECTED', 'Rejected'),
    ]

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=50)       # e.g., SIGNUP_CREATE, CAPACITY_UPDATE
    target = models.CharField(max_length=100)      # e.g., SHF-01
    old_state = models.TextField(blank=True)
    new_state = models.TextField(blank=True)
    result = models.CharField(max_length=15, choices=RESULT_CHOICES)
    reason = models.CharField(max_length=255, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.timestamp:%H:%M:%S} | {self.action} | {self.result}"