# Kitafino Meal Plan

Kitafino Meal Plan is a Home Assistant custom integration for showing Kitafino meal-plan data as native Home Assistant entities.

## Status

Version `1.3.4` provides:

- HACS custom repository installation
- Home Assistant minimum version `2026.6.4`
- Initial Home Assistant UI credential setup
- One independently authenticated config entry and entity set per child
- Native weekday image entities with 57 bundled meal photos, a standard fallback image, and a dashboard example
- Reliable scheduled refresh at the configured Home Assistant local time
- Immediate native entity updates after scheduled and manual refreshes
- Weekday meal sensors and pictures that stay empty for gaps in the plan after refreshes and restarts
- Rate-limited, privacy-safe success logging for operational visibility
- Reauthentication, reconfiguration, and MQTT options
- Legacy shared-source Current Week sensors remain compatible
- Next Week support deferred until reliable Kitafino evidence exists
- Secure handling of credentials, cookies, diagnostics, fixtures, and examples

The integration includes Home Assistant runtime wiring, authenticated Kitafino retrieval, parsing for the currently observed Kitafino meal-page structure, stale snapshot handling, manual refresh, child-owned Current Week sensors with legacy shared compatibility, redacted diagnostics, and optional MQTT publishing.

## Multiple Children and Legacy Entries

Add the integration once per child. Each setup needs that child's Kitafino credentials and an immutable public slug. Slugs use 1-32 lowercase letters, numbers, or underscores; `shared` is reserved for new entries. Credentials may be identical between entries, but every new-entry slug must be unique.

Existing entries created before per-child setup continue in legacy shared mode with their existing entity IDs and options. Historical legacy child rows, including a `shared` row, remain saveable. To convert an entry, remove it and add one new entry per child; credentials and entities are never converted automatically.

Next Week support is deferred until Kitafino exposes it reliably enough to test. Current Week sensors do not depend on Next Week data, and missing or inconsistent Next Week source data should not make Current Week sensors unavailable.

## Entities and Attributes

Each new child entry exposes one health sensor and one Current Week meal sensor per weekday:

- `sensor.speiseplan_{slug}_health`
- `sensor.speiseplan_{slug}_current_{weekday}`

Legacy shared entries retain:

- `sensor.speiseplan_health`
- `sensor.speiseplan_shared_current_{weekday}` where `{weekday}` is `monday`, `tuesday`, `wednesday`, `thursday`, or `friday`

Each weekday can have an order or stay empty. If Kitafino lists meals for Monday, Wednesday and Friday, the sensors and pictures for Tuesday and Thursday stay unavailable, even after a restart. Confirmed orders show the sanitized meal text and have `stale: false`.

On Saturday and Sunday, refreshes use the week starting the upcoming Monday in Home Assistant local time. The integration checks numeric dates in Kitafino's weekday headings against the displayed week. Undated weekdays are assigned to that week.

Home Assistant stores the latest successful plan per integration entry. Kitafino sometimes stops listing earlier days as the week progresses. After a successful refresh, only past meals from the same week before the first listed day can return with `stale: true`. A day shown without an order also counts as a listed day. Missing orders for today or a future day always clear the meal and picture. If a refresh fails, cached meals from the displayed week may appear as stale.

The integration checks for cancellations at setup and on each scheduled or manual refresh. If you cancel after the daily refresh (default 06:00), run the `speiseplan.refresh` action that day. Once Kitafino stops showing the beginning of the week, the integration cannot tell which earlier orders were canceled.

Meal sensor attributes are stable and non-secret:

- `child_key`
- `week_kind`
- `iso_year`
- `iso_week`
- `weekday`
- `source_date`
- `last_successful_update`
- `stale`
- `shared_source`

The health sensor state is one of the integration health values such as `ok`, `stale`, `login_failed`, `network_error`, `parse_error`, or `unknown_error`. Health attributes include `last_successful_update`, `last_error`, `configured_child_count`, `shared_source`, `parser_version`, and `fetched_at`.

Entity states, attributes, diagnostics, and examples must not contain Kitafino credentials, cookies, raw HTML, raw request/response bodies, or account identifiers.

## Meal Pictures in a Dashboard

Each weekday has a companion image entity named `image.speiseplan_{slug}_current_{weekday}`. For a legacy entry, use `shared` in place of `{slug}`. Home Assistant's image proxy serves the JPG with a rotating access token. The files are installed with the integration. Each `Bilddatei` is relative to the directory containing the catalog. `Anzahl` records statistics. [Gerichte.csv](custom_components/speiseplan/meal_pictures/Gerichte.csv), [Home Assistant image entities](https://contributors.home-assistant.io/core/entities/image/#fetching-and-caching)

The matcher tries exact `Gericht` names, then unique normalized matches for the full dish, then explicit `Ausweichvarianten`. Use `Varianten` for alternate names for the same dish and `Ausweichvarianten` for full menu texts that may use this picture as a fallback. If those lookups miss, `Hauptgericht` defines the required components, such as `Kartoffelgnocchi mit Tomatensoße`. A unique match can include extra sides. Separate alternate names in each column with `|`. The dashboard displays the original menu text.

Unknown or ambiguous dishes use the bundled `Bilder/standard.jpg`. Home Assistant logs unmatched original menu texts for catalog maintenance, with duplicate recent texts suppressed.

After installing this version and restarting Home Assistant, add a Markdown card to your dashboard and paste the YAML below. Replace `kind_1` with your child slug or use `shared` for a legacy entry. [Home Assistant Markdown card documentation](https://www.home-assistant.io/dashboards/markdown/)

```yaml
type: markdown
title: Speiseplan
content: |
  {% set slug = 'kind_1' %}
  {% set weekdays = {'monday': 'Montag', 'tuesday': 'Dienstag', 'wednesday': 'Mittwoch',
                     'thursday': 'Donnerstag', 'friday': 'Freitag'} %}
  <table role="presentation">
  {% for weekday, name in weekdays.items() -%}
    {% set suffix = 'speiseplan_' ~ slug ~ '_current_' ~ weekday -%}
    {% set entity = 'sensor.' ~ suffix -%}
    {% set image_entity = 'image.' ~ suffix -%}
    {% set picture = state_attr(image_entity, 'entity_picture') -%}
    <tr>
      <td><strong>{{ name }}</strong><br>
        {{ states(entity) | e if has_value(entity) else 'Kein Menü verfügbar' }}
      </td>
      <td>{% if picture and has_value(image_entity) and has_value(entity) %}<img src="{{ picture | e }}&amp;v={{ states(image_entity) | urlencode }}" width="144" alt="">{% endif %}</td>
    </tr>
  {% endfor -%}
  </table>
```

## Optional MQTT Publishing

MQTT publishing is disabled by default. When enabled in the integration options, Speiseplan publishes sanitized snapshot-derived payloads through Home Assistant's existing MQTT integration. The integration does not store or request separate broker credentials.

Published topics use the stable prefix `speiseplan/{entry_id}`:

- `speiseplan/{entry_id}/snapshot`
- `speiseplan/{entry_id}/health`
- `speiseplan/{entry_id}/meal/{source}/{week}/{day}`

For new entries, `{source}` is the configured child slug. Legacy shared entries continue using `shared`. `{week}` is `current`, and `{day}` is one of `monday`, `tuesday`, `wednesday`, `thursday`, or `friday`. Topic segments are sanitized before publication.

MQTT messages are published with QoS `0` and retained messages disabled.

Snapshot payload shape:

```json
{
  "health": {
    "state": "ok",
    "last_error": null,
    "last_successful_update": "2026-07-14T06:00:00+02:00",
    "fetched_at": "2026-07-14T06:00:00+02:00",
    "shared_source": false,
    "parser_version": "kitafino-html-v2"
  },
  "fetched_at": "2026-07-14T06:00:00+02:00",
  "last_successful_update": "2026-07-14T06:00:00+02:00",
  "shared_source": false,
  "parser_version": "kitafino-html-v2",
  "configured_child_count": 1,
  "entries": []
}
```

Health payload shape:

```json
{
  "state": "ok",
  "last_error": null,
  "last_successful_update": "2026-07-14T06:00:00+02:00",
  "fetched_at": "2026-07-14T06:00:00+02:00",
  "shared_source": false,
  "parser_version": "kitafino-html-v2"
}
```

Meal payload shape:

```json
{
  "source": "lena",
  "week": "current",
  "day": "monday",
  "meal_text": "Pasta",
  "source_date": "2026-07-14",
  "fetched_at": "2026-07-14T06:00:00+02:00",
  "stale": false,
  "shared_source": false,
  "iso_year": 2026,
  "iso_week": 29
}
```

Payloads must not contain Kitafino username, password, cookies, tokens, raw HTML, raw request/response bodies, diagnostic dumps, sensitive headers, account IDs, or child display names. Known unsafe values are redacted before publication.

## Installation

1. Add this repository as a HACS custom repository of type `Integration`.
2. Install the Speiseplan integration through HACS.
3. Restart Home Assistant if HACS asks for it.
4. Add the integration through the Home Assistant UI and enter one child's slug and Kitafino credentials.
5. Repeat step 4 for every additional child.

## Repository Setup

Repository URL: https://github.com/chha25/Kitafino-Meal-Plan

## Security

Do not commit real Kitafino credentials, cookies, account IDs, household data, raw Kitafino HTML, request bodies, or response bodies.

Examples must use placeholders such as `<kitafino_username>` and `<kitafino_password>`.

## Development

Install development dependencies with:

```bash
python -m pip install -r requirements-dev.txt
```

Run tests with:

```bash
python -m pytest
```

The integration keeps runtime modules import-safe and avoids network access during import.

GitHub Actions runs the same test command on pushes to `main` and pull requests.

## License

MIT. See [LICENSE](LICENSE).
