# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.3.4] - 2026-12-20

### Fixed

- Keep gaps anywhere in the meal plan empty after a refresh or restart. If Kitafino lists meals on Monday, Wednesday and Friday, Tuesday and Thursday stay empty, including their pictures.
- Use the upcoming Monday's week on weekend refreshes. Check dates on orders and cancellations so entries from other weeks cannot overwrite the displayed plan, even across New Year.
- Clear canceled meals and their pictures on the next successful refresh, including cancellations made the evening before or on the day of the meal.

If you cancel after the daily refresh, run `speiseplan.refresh` that day so Home Assistant can pick up the change before Kitafino hides past days.

## [1.3.3] - 2026-12-13

### Fixed

- Match all 57 meal photos by their cataloged main dishes when menus list different sides or garnishes.
- Use distinguishing sauces and sides when several photos cover the same main dish. Ambiguous matches use the standard picture.

## [1.3.2] - 2026-12-13

### Added

- Bundle a standard image for unknown or ambiguous meals and log unmatched menu names for catalog maintenance.

### Fixed

- Match equivalent spellings and menu terms across the meal photo catalog. Give exact dish names priority and use explicit catalog fallbacks for different sides.

## [1.3.1] - 2026-12-11

### Fixed

- Restore previously loaded meals for omitted past days in the current week after a Home Assistant restart.
- Clear canceled meals and their pictures after a successful refresh, including when the last order is canceled.

## [1.3.0] - 2026-12-11

### Added

- Native Current Week image entities for child and legacy shared entries, using Home Assistant's image proxy.
- 57 meal photos bundled with the integration and a dashboard example that shows the meal text alongside its photo when available.

## [1.2.0] - 2026-10-10

### Added

- Successful refreshes now emit rate-limited, privacy-safe operational logs at most once per config entry and refresh phase per hour.

### Fixed

- The configured daily refresh now runs reliably at the selected Home Assistant local time.
- Refreshed snapshots propagate immediately to native Home Assistant entities after scheduled and manual refreshes.

## [1.1.1] - 2026-07-21

### Fixed

- Successful partial refreshes retain omitted, previously known meals from the same owner and ISO week as stale instead of making those weekday entities unavailable.

## [1.1.0] - 2026-07-20

### Added

- One independently authenticated Home Assistant config entry per child.
- Immutable child slugs with collision-free health and weekday meal entities.
- Local Home Assistant brand icon with transparent background.

### Changed

- Fresh, cached, and stale meal data is isolated by the owning child slug.
- Legacy entries remain available in shared-source mode until manually replaced.
- Reauthentication preserves child slugs and entity identities.

### Fixed

- Shared, foreign, mixed, or unattributed cached meals cannot be relabeled for another child.
- Unavailable child sensors retain child-owned, non-shared attribution.

## [1.0.0] - 2026-07-19

### Added

- HACS-compatible Home Assistant custom integration packaging.
- UI configuration, options, reauthentication, and reconfiguration flows.
- Shared Current Week meal sensors for Monday through Friday.
- Health sensor with freshness attributes and stale snapshot recovery.
- Configurable update schedule and throttled manual refresh service.
- Optional sanitized MQTT snapshot, health, and meal publishing.
- Redacted diagnostics and operational failure classification.
- Parsing for the currently observed Kitafino structure, returning one selected meal per weekday.
- Parser strategy `kitafino-html-v2` with legacy fixture compatibility.
- Authentication through the dedicated Kitafino authentication and user endpoints.
- Manually triggered GitHub Actions workflow for tested GitHub releases.

### Fixed

- Corrected the Kitafino meal-plan endpoint.
- Reconciled conflicting parent-domain and user-host `PHPSESSID` cookies.
- Distinguished network, authentication, and parser failures without exposing response content.
- Release creation supplies the repository explicitly when no Git checkout is present.

### Security

- Credentials are stored by Home Assistant in config-entry data and excluded from logs, diagnostics, and public outputs.
- Session cookies remain memory-only and are never logged or persisted.
- Diagnostics, MQTT payloads, fixtures, and repository examples exclude raw HTML, account identifiers, and sensitive HTTP data.
- Local investigation material under `.private/` is excluded from version control.

[Unreleased]: https://github.com/chha25/Kitafino-Meal-Plan/compare/v1.3.4...HEAD
[1.3.4]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.3.4
[1.3.3]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.3.3
[1.3.2]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.3.2
[1.3.1]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.3.1
[1.3.0]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.3.0
[1.2.0]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.2.0
[1.1.1]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.1.1
[1.1.0]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.1.0
[1.0.0]: https://github.com/chha25/Kitafino-Meal-Plan/releases/tag/v1.0.0
