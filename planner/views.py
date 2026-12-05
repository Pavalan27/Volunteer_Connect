from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from .models import Shift, Signup, Zone, Event, Announcement, Attendance, AuditLog


def _get_profile(user):
    return getattr(user, 'profile', None)


def _log_audit(actor, action, target, old_state, new_state, result, reason=''):
    AuditLog.objects.create(
        actor=actor,
        action=action,
        target=target,
        old_state=old_state,
        new_state=new_state,
        result=result,
        reason=reason,
    )


def _deny_403(request, msg):
    return render(request, 'planner/error_403.html', {'message': msg}, status=403)


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect('dashboard')
        messages.error(request, 'Invalid username or password.')
    return render(request, 'planner/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard_view(request):
    profile = _get_profile(request.user)
    query = request.GET.get('q', '').strip()
    zone_filter = request.GET.get('zone', '').strip()
    status_filter = request.GET.get('status', '').strip()

    shifts = Shift.objects.select_related('zone', 'event').prefetch_related('signups').order_by('start_time')
    if query:
        shifts = shifts.filter(Q(title__icontains=query) | Q(shift_code__icontains=query))
    if zone_filter:
        shifts = shifts.filter(zone__zone_code=zone_filter)

    user_confirmed = list(
        Signup.objects.filter(volunteer=request.user, status='CONFIRMED').select_related('shift')
    )
    user_shift_ids = {s.shift_id for s in user_confirmed}

    shift_cards = []
    for sh in shifts:
        is_joined = sh.id in user_shift_ids
        has_clash = any(
            (c.shift_id != sh.id and c.shift.start_time < sh.end_time and c.shift.end_time > sh.start_time)
            for c in user_confirmed
        )
        is_full = sh.confirmed_count >= sh.capacity
        if status_filter == 'OPEN' and is_full:
            continue
        if status_filter == 'FULL' and not is_full:
            continue

        shift_cards.append({
            'shift': sh,
            'is_joined': is_joined,
            'has_clash': has_clash and not is_joined,
            'is_full': is_full,
        })

    total_capacity = sum(sh.capacity for sh in Shift.objects.all())
    total_filled = Signup.objects.filter(status='CONFIRMED').count()

    context = {
        'profile': profile,
        'shift_cards': shift_cards,
        'zones': Zone.objects.all(),
        'events': Event.objects.all(),
        'announcements': Announcement.objects.order_by('-created_at')[:5],
        'audit_logs': AuditLog.objects.select_related('actor')[:10],
        'signups_for_attendance': Signup.objects.filter(status='CONFIRMED').select_related(
            'volunteer', 'shift', 'attendance'
        ).order_by('shift__start_time'),
        'total_shifts': Shift.objects.count(),
        'total_filled': total_filled,
        'total_vacancies': max(0, total_capacity - total_filled),
        'my_shifts_count': len(user_shift_ids),
        'query': query,
        'zone_filter': zone_filter,
        'status_filter': status_filter,
        'server_time': timezone.localtime().strftime('%I:%M:%S %p'),
    }
    return render(request, 'planner/dashboard.html', context)


@login_required
@require_POST
def signup_shift_view(request, shift_id):
    profile = _get_profile(request.user)
    if not profile or not profile.is_approved:
        _log_audit(request.user, 'SIGNUP_CREATE', f'SHIFT-{shift_id}', '-', '-', 'REJECTED', 'Unapproved account')
        return _deny_403(request, 'Your account role is pending approval. Action denied.')

    with transaction.atomic():
        shift = get_object_or_404(Shift.objects.select_for_update(), id=shift_id)

        if Signup.objects.filter(volunteer=request.user, shift=shift, status='CONFIRMED').exists():
            _log_audit(request.user, 'SIGNUP_CREATE', shift.shift_code, 'CONFIRMED', 'CONFIRMED', 'REJECTED', 'Duplicate signup')
            messages.warning(request, f'You are already signed up for {shift.shift_code}.')
            return redirect('dashboard')

        confirmed_count = Signup.objects.filter(shift=shift, status='CONFIRMED').count()
        if confirmed_count >= shift.capacity:
            _log_audit(request.user, 'SIGNUP_CREATE', shift.shift_code, f'{confirmed_count}/{shift.capacity}', 'FULL', 'REJECTED', 'Capacity full')
            messages.error(request, f'{shift.shift_code} is already FULL!')
            return redirect('dashboard')

        clash = Signup.objects.filter(
            volunteer=request.user,
            status='CONFIRMED',
            shift__start_time__lt=shift.end_time,
            shift__end_time__gt=shift.start_time,
        ).select_related('shift').first()

        if clash:
            _log_audit(request.user, 'SIGNUP_CREATE', shift.shift_code, '-', 'CLASH', 'REJECTED', f'Clashes with {clash.shift.shift_code}')
            messages.error(request, f'Time clash! Overlaps with your shift {clash.shift.shift_code}.')
            return redirect('dashboard')

        withdrawn = Signup.objects.filter(volunteer=request.user, shift=shift, status='WITHDRAWN').first()
        if withdrawn:
            withdrawn.status = 'CONFIRMED'
            withdrawn.save()
            signup = withdrawn
        else:
            signup = Signup.objects.create(volunteer=request.user, shift=shift, status='CONFIRMED')

        Attendance.objects.get_or_create(signup=signup)
        _log_audit(
            request.user,
            'SIGNUP_CREATE',
            shift.shift_code,
            f'{confirmed_count}/{shift.capacity}',
            f'{confirmed_count + 1}/{shift.capacity}',
            'ACCEPTED',
            'Volunteer confirmed',
        )
        messages.success(request, f'Successfully joined {shift.title} ({shift.shift_code})!')

    return redirect('dashboard')


@login_required
@require_POST
def withdraw_shift_view(request, shift_id):
    with transaction.atomic():
        shift = get_object_or_404(Shift.objects.select_for_update(), id=shift_id)
        signup = Signup.objects.filter(volunteer=request.user, shift=shift, status='CONFIRMED').first()
        if not signup:
            messages.warning(request, 'No active signup found to withdraw.')
            return redirect('dashboard')

        signup.status = 'WITHDRAWN'
        signup.save()
        _log_audit(request.user, 'SIGNUP_WITHDRAW', shift.shift_code, 'CONFIRMED', 'WITHDRAWN', 'ACCEPTED', 'Volunteer withdrew')
        messages.info(request, f'Withdrawn from {shift.shift_code}.')
    return redirect('dashboard')


@login_required
@require_POST
def update_capacity_view(request, shift_id):
    profile = _get_profile(request.user)
    if not profile or not profile.is_approved or profile.role not in ('ORGANIZER', 'ADMIN'):
        _log_audit(request.user, 'CAPACITY_UPDATE', f'SHIFT-{shift_id}', '-', '-', 'REJECTED', 'Unauthorized role')
        return _deny_403(request, 'Only approved Organizers or Admins can change shift capacity.')

    try:
        new_cap = int(request.POST.get('capacity', 0))
    except ValueError:
        new_cap = 0

    if new_cap < 1:
        messages.error(request, 'Capacity must be at least 1.')
        return redirect('dashboard')

    with transaction.atomic():
        shift = get_object_or_404(Shift.objects.select_for_update(), id=shift_id)
        old_cap = shift.capacity
        shift.capacity = new_cap
        shift.save()
        _log_audit(
            request.user,
            'CAPACITY_UPDATE',
            shift.shift_code,
            f'capacity={old_cap}',
            f'capacity={new_cap}',
            'ACCEPTED',
            'Mid-session capacity updated',
        )
        messages.success(request, f'{shift.shift_code} capacity updated: {old_cap} -> {new_cap}.')
    return redirect('dashboard')


@login_required
@require_POST
def create_announcement_view(request):
    profile = _get_profile(request.user)
    if not profile or not profile.is_approved or profile.role not in ('ORGANIZER', 'ADMIN'):
        return _deny_403(request, 'Only Organizers or Admins can post announcements.')

    msg = request.POST.get('message', '').strip()
    event = Event.objects.first()
    if msg and event:
        Announcement.objects.create(event=event, message=msg, created_by=request.user)
        _log_audit(request.user, 'ANNOUNCEMENT_POST', event.event_code, '-', msg[:60], 'ACCEPTED')
        messages.success(request, 'Live announcement published!')
    return redirect('dashboard')


@login_required
@require_POST
def mark_attendance_view(request, signup_id):
    profile = _get_profile(request.user)
    if not profile or not profile.is_approved or profile.role not in ('ZONE_LEAD', 'ORGANIZER', 'ADMIN'):
        return _deny_403(request, 'Only Zone Leads or Organizers can mark attendance.')

    status_val = request.POST.get('status', 'PRESENT')
    if status_val not in ('PRESENT', 'ABSENT'):
        status_val = 'PRESENT'

    signup = get_object_or_404(Signup, id=signup_id)
    att, _ = Attendance.objects.get_or_create(signup=signup)
    old_status = att.status
    att.status = status_val
    att.marked_by = request.user
    att.save()
    _log_audit(
        request.user,
        'ATTENDANCE_MARK',
        f'{signup.volunteer.username}@{signup.shift.shift_code}',
        old_status,
        status_val,
        'ACCEPTED',
    )
    messages.success(request, f'Marked {signup.volunteer.username} as {status_val}.')
    return redirect('dashboard')


@login_required
def live_status_api(request):
    shifts_data = []
    total_cap = 0
    total_filled = 0

    for sh in Shift.objects.select_related('zone').prefetch_related('signups').order_by('start_time'):
        filled = sh.confirmed_count
        total_cap += sh.capacity
        total_filled += filled
        shifts_data.append({
            'id': sh.id,
            'shift_code': sh.shift_code,
            'filled': filled,
            'capacity': sh.capacity,
            'vacancies': sh.vacancies,
            'fill_percentage': sh.fill_percentage,
            'is_overbooked': sh.is_overbooked,
        })

    announcements = [
        {'message': a.message, 'time': timezone.localtime(a.created_at).strftime('%I:%M %p')}
        for a in Announcement.objects.order_by('-created_at')[:3]
    ]
    logs = [
        {
            'time': timezone.localtime(l.timestamp).strftime('%I:%M:%S %p'),
            'actor': l.actor.username if l.actor else 'system',
            'action': l.action,
            'target': l.target,
            'result': l.result,
            'reason': l.reason,
        }
        for l in AuditLog.objects.select_related('actor')[:8]
    ]

    return JsonResponse({
        'server_time': timezone.localtime().strftime('%I:%M:%S %p'),
        'total_filled': total_filled,
        'total_vacancies': max(0, total_cap - total_filled),
        'shifts': shifts_data,
        'announcements': announcements,
        'logs': logs,
    })