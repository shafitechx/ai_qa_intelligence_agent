# QA Intelligence Report — BT-9367

**Ticket:** BT-9367 — [MM] Add the enable/disable flow
**Type:** Sub-task | **Status:** Awaiting Deployment to UAT
**Priority:** No Priority | **Labels:** None
**Parent:** BT-9357 — Self Admin - Allow Admins to Re-Activate/Deactive Users (Awaiting Validation On Test)
**Generated:** 2026-05-21 | **Source:** AI QA Intelligence Agent (claude-sonnet-4-6)

---

## Feature Summary

The enable/disable flow feature allows administrators to manage user access directly from the Self Admin page in Bench, enabling them to disable and re-enable users without submitting support tickets or leaving the application. This feature impacts the UserStore and AdminUserChecker components, and has a significant business impact as it streamlines user management and reduces the need for external support.

---

## Impacted Modules

- UserStore — stores user data and manages user sessions
- AdminUserChecker — checks user permissions and roles for administrative actions

---

## Business Rules

- Disable requires confirmation modal showing user name and role
- Re-enable does not require confirmation modal
- Disabled users lose Bench access and have their sessions invalidated

---

## Functional Coverage

Verified clicking disable action on an active user opens UserStatusConfirmationModal - PASS
Verified confirming disable action marks user as disabled and updates user row - PASS
Verified clicking re-enable action on a disabled user restores user to active status - PASS
Verified re-enabled user can log into Bench with previous role and permissions - PASS

---

## Validation Coverage

Verified attempting to disable a user without permission returns 403 Forbidden - PASS
Verified attempting to re-enable a user without permission returns 403 Forbidden - PASS
Verified disabling a user with active sessions invalidates their session - PASS

---

## UI Coverage

Verified UserStatusConfirmationModal displays user name and role - PASS
Verified disabled user row shows disabled visual indicator - PASS
Verified tooltip text for disable icon is 'Deactivate user' - PASS
Verified tooltip text for re-enable icon is 'Activate user' - PASS

---

## API Coverage

Verified PATCH /bench/users/{userId} with disable action returns 200 OK - PASS
Verified PATCH /bench/users/{userId} with re-enable action returns 200 OK - PASS
Verified GET /bench/users/{userId} after disable returns user with disabled status - PASS

---

## Risk Areas

- HIGH: Failing to invalidate sessions for disabled users could allow unauthorized access
- MEDIUM: Incorrectly handling user permissions could lead to unintended access or actions
- LOW: UI issues with confirmation modal or tooltips could cause minor user frustration

---

## Missing Validations

- Missing: Validation for concurrent disable and re-enable actions - this could lead to inconsistent user state
- Missing: Validation for disabling or re-enabling users with specific roles or permissions - this could lead to unintended access or actions

---

## Regression Recommendations

- Regression test the UserStore and AdminUserChecker components to ensure user data and permissions are correctly updated
- Regression test the disable and re-enable flows to ensure correct behavior and error handling

---

## Related Documentation

- BT-9357 — [User Story | Awaiting Validation On Test]

---

*AI QA Intelligence Agent — claude-sonnet-4-6 — 2026-05-21 — Ticket: BT-9367 | Parent: BT-9357*