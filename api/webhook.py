"""
Tstokes Digital — Meta Lead Webhook
====================================
Deployed on Vercel as a serverless function.
Receives Meta lead webhook events in real time.
For each new lead:
  1. Routes to the correct client based on form ID
  2. Creates a GHL contact with all qualifying fields
  3. Adds the contact to the correct GHL pipeline
  4. Fires a Telegram notification to the correct client group

Endpoint: GET  /api/webhook  — Meta verification challenge
          POST /api/webhook  — Incoming lead event
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import requests
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs

# =====================================================================
# CREDENTIALS
# =====================================================================
META_TOKEN      = os.environ.get('META_TOKEN', 'EAANEq43j5aUBRP5hgIjol00rW7cMA5kI6EtAnVINZBNOvRwRV9ZC4SfTDvwAzOaRL50QjTvtFNoN2jBYFC9eMmFkWivgNh7sXdeEkNRMWVbquZBUqoZCqT5o59T584SY8G1PyoB2qRdaXzDJLvsH9xGHP2KIPluYeJm4ERHEvZAsTv2xYrBOOc59li76XsAZDZD')
GHL_API         = os.environ.get('GHL_API', 'pit-bb920c24-fec7-4973-a190-9de782cad58e')
LOCATION_ID     = os.environ.get('GHL_LOCATION_ID', 'ZNZbfbOSBHQzj8apFhli')
VERIFY_TOKEN    = os.environ.get('META_VERIFY_TOKEN', 'tstokes_webhook_2026')

META_BASE = 'https://graph.facebook.com/v19.0'
GHL_BASE  = 'https://services.leadconnectorhq.com'
GHL_HEADERS = {
    'Authorization': f'Bearer {GHL_API}',
    'Content-Type': 'application/json',
    'Version': '2021-07-28'
}

# =====================================================================
# PER-CLIENT TELEGRAM CREDENTIALS
# =====================================================================
TELEGRAM_CLIENTS = {
    'Kenya Safari Booking': {
        'bot_token': os.environ.get('TG_SAFARI_BOT', '8367509238:AAGvdirUug4f7DDvFI9uKOlK5Mn3jGm2hms'),
        'chat_id':   os.environ.get('TG_SAFARI_CHAT', '-5296228330'),
    },
    'Omega Driveways': {
        'bot_token': os.environ.get('TG_OMEGA_BOT', '8636051575:AAGZ7FCOk5ZipmSsi527Mc077LpxCZ9HM_Y'),
        'chat_id':   os.environ.get('TG_OMEGA_CHAT', '-5127178794'),
    },
    'T-Stokes Digital': {
        'bot_token': os.environ.get('TG_TSTOKES_BOT', '8392482791:AAE_YbfCzaSD3ZoI0oTyPkMJXTtpuLXkjfM'),
        'chat_id':   os.environ.get('TG_TSTOKES_CHAT', '-4913895199'),
    },
}

# =====================================================================
# CLIENT ROUTING MAP  (Meta Form ID -> client config)
# Add new clients here as you scale
# =====================================================================
CLIENT_MAP = {
    '1526688302214679': {
        'client':      'Kenya Safari Booking',
        'emoji':       '🦁',
        'pipeline_id': 'LujQbFyiJUkqmY4gIZ1h',
        'stage_id':    '42931a77-5f9e-414e-ab93-dc0246069d55',
        'tags':        ['Kenya Safari', 'Instant Form', 'Meta Lead'],
        'deal_value':  5000,
        'custom_fields': {
            'travel_timeline': '041VpXdOJhQGnsUjweSW',
            'group_size':      'XSWr21cGhXCD0dZbFXTf',
            'budget':          'EZs5gU9fPUwpbwJDwdTK',
            'experience':      'tCj6X3CZz9DlsjQrSmXT',
            'lead_source':     'bxl6Ro2o9BQjT2h8esRj',
        }
    },
    # Omega Driveways — add form ID when instant form is created
    # 'OMEGA_FORM_ID': { ... }

    # T-Stokes Digital — Agency Qualifier Form v1
    '1315824660363148': {
        'client':      'T-Stokes Digital',
        'emoji':       '📱',
        'pipeline_id': 'p0bjC22SRn77F1WKEuDH',
        'stage_id':    '8c2ea3bf-4095-4f6a-b8c0-8fde5abbaaa2',
        'tags':        ['T-Stokes Digital', 'Agency Lead', 'Instant Form', 'Meta Lead'],
        'deal_value':  2500,
        'custom_fields': {
            'business_type':      'O4a2gXsmo5B5QFQJ30wb',
            'monthly_revenue':    'FjPvjWxTx2GRuAC3e719',
            'running_ads':        'MQN9VCLbE0LRhx2FBWxq',
            'marketing_budget':   'aIK5Bff9Xcjl4c2WFS95',
            'biggest_challenge':  'Lukm8cTF9AmhU7oMJffC',
        }
    },
}


# =====================================================================
# HELPERS
# =====================================================================

def fetch_lead_details(lead_id):
    """Fetch full lead field data from Meta API."""
    r = requests.get(f'{META_BASE}/{lead_id}', params={
        'access_token': META_TOKEN,
        'fields': 'id,created_time,field_data,form_id'
    }, timeout=10)
    return r.json()


def parse_fields(lead_data):
    """Convert Meta field_data array to a flat dict."""
    return {
        item['name']: item['values'][0] if item['values'] else '—'
        for item in lead_data.get('field_data', [])
    }


def create_ghl_contact(fields, config):
    name  = fields.get('full_name', fields.get('name', ''))
    email = fields.get('email', '')
    phone = fields.get('phone_number', fields.get('phone', ''))
    parts = name.strip().split(' ', 1)
    first = parts[0] if parts else ''
    last  = parts[1] if len(parts) > 1 else ''

    cf_map = config.get('custom_fields', {})
    custom_fields_payload = []
    # Generic field mapping: if the GHL field key matches a Meta form field key, map it
    field_key_map = {
        'travel_timeline': fields.get('travel_timeline'),
        'group_size':      fields.get('group_size'),
        'budget':          fields.get('budget_per_person'),
        'experience':      fields.get('experience_type'),
        'business_type':   fields.get('business_type'),
        'monthly_revenue': fields.get('monthly_revenue'),
        'running_ads':     fields.get('running_ads'),
        'marketing_budget':fields.get('marketing_budget'),
        'biggest_challenge':fields.get('biggest_challenge'),
    }
    for cf_key, cf_id in cf_map.items():
        if cf_key == 'lead_source':
            custom_fields_payload.append({'id': cf_id, 'value': f'{config["client"]} — Meta Instant Form'})
        elif field_key_map.get(cf_key):
            custom_fields_payload.append({'id': cf_id, 'value': field_key_map[cf_key]})

    payload = {
        'locationId': LOCATION_ID,
        'firstName': first,
        'lastName': last,
        'email': email,
        'phone': phone,
        'tags': config['tags'],
        'source': f'{config["client"]} — Meta Instant Form',
    }
    if custom_fields_payload:
        payload['customFields'] = custom_fields_payload

    r = requests.post(f'{GHL_BASE}/contacts/', headers=GHL_HEADERS, json=payload, timeout=10)
    result = r.json()
    if r.status_code in [200, 201]:
        return result.get('contact', {}).get('id') or result.get('id')
    return None


def add_to_pipeline(contact_id, name, config):
    payload = {
        'locationId': LOCATION_ID,
        'name': f'{config["client"]} — {name}',
        'pipelineId': config['pipeline_id'],
        'pipelineStageId': config['stage_id'],
        'contactId': contact_id,
        'status': 'open',
        'monetaryValue': config.get('deal_value', 1000)
    }
    r = requests.post(f'{GHL_BASE}/opportunities/', headers=GHL_HEADERS, json=payload, timeout=10)
    result = r.json()
    if r.status_code in [200, 201]:
        return result.get('opportunity', {}).get('id') or result.get('id')
    return None


def send_telegram(message, client_name):
    creds = TELEGRAM_CLIENTS.get(client_name, {})
    bot_token = creds.get('bot_token')
    chat_id   = creds.get('chat_id')
    if not bot_token or not chat_id:
        return False
    r = requests.post(
        f'https://api.telegram.org/bot{bot_token}/sendMessage',
        json={'chat_id': chat_id, 'text': message, 'parse_mode': 'Markdown'},
        timeout=10
    )
    return r.json().get('ok', False)


def format_message(fields, config, created_time):
    name       = fields.get('full_name', fields.get('name', '—'))
    email      = fields.get('email', '—')
    phone      = fields.get('phone_number', fields.get('phone', '—'))
    timeline   = fields.get('travel_timeline', '')
    group      = fields.get('group_size', '')
    budget     = fields.get('budget_per_person', '')
    experience = fields.get('experience_type', '')

    try:
        dt = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
        time_str = dt.strftime('%d %b %Y, %H:%M UTC')
    except Exception:
        time_str = created_time or datetime.now(timezone.utc).strftime('%d %b %Y, %H:%M UTC')

    emoji  = config['emoji']
    client = config['client']

    # Agency-specific fields
    biz_type    = fields.get('business_type', '')
    revenue     = fields.get('monthly_revenue', '')
    ads         = fields.get('running_ads', '')
    mkt_budget  = fields.get('marketing_budget', '')
    challenge   = fields.get('biggest_challenge', '')

    lines = [
        f"{emoji} *NEW LEAD — {client}*\n",
        f"👤 *Name:* {name}",
        f"📧 *Email:* {email}",
        f"📞 *Phone:* {phone}",
    ]
    # Safari fields
    if timeline:   lines.append(f"✈️ *Travel Timeline:* {timeline}")
    if group:      lines.append(f"👥 *Group Size:* {group}")
    if budget:     lines.append(f"💰 *Budget/Person:* {budget}")
    if experience: lines.append(f"🌍 *Experience:* {experience}")
    # Agency fields
    if biz_type:   lines.append(f"🏢 *Business Type:* {biz_type}")
    if revenue:    lines.append(f"💷 *Monthly Revenue:* {revenue}")
    if ads:        lines.append(f"📊 *Running Ads:* {ads}")
    if mkt_budget: lines.append(f"💵 *Marketing Budget:* {mkt_budget}")
    if challenge:  lines.append(f"⚠️ *Biggest Challenge:* {challenge}")
    lines += [
        f"\n🕐 *Received:* {time_str}",
        f"📋 *Pipeline:* {client} → New Lead",
        f"\n➡️ _Follow up within 5 minutes for best conversion rate._"
    ]
    return '\n'.join(lines)


def process_lead(lead_id):
    """Fetch lead from Meta, route to correct client, push to GHL + Telegram."""
    lead_data = fetch_lead_details(lead_id)
    form_id   = str(lead_data.get('form_id', ''))
    config    = CLIENT_MAP.get(form_id)

    if not config:
        print(f'Unknown form_id: {form_id} — no routing config found')
        return

    fields     = parse_fields(lead_data)
    name       = fields.get('full_name', fields.get('name', 'Unknown'))
    created_at = lead_data.get('created_time', '')

    # 1. Create GHL contact
    contact_id = create_ghl_contact(fields, config)

    # 2. Add to pipeline
    if contact_id:
        add_to_pipeline(contact_id, name, config)

    # 3. Send Telegram
    msg = format_message(fields, config, created_at)
    send_telegram(msg, config['client'])


# =====================================================================
# VERCEL SERVERLESS HANDLER
# =====================================================================

class handler(BaseHTTPRequestHandler):

    def do_GET(self):
        """Meta webhook verification."""
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        mode      = params.get('hub.mode', [None])[0]
        token     = params.get('hub.verify_token', [None])[0]
        challenge = params.get('hub.challenge', [None])[0]

        if mode == 'subscribe' and token == VERIFY_TOKEN:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(challenge.encode())
        else:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b'Forbidden')

    def do_POST(self):
        """Receive Meta lead webhook event."""
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length)

        try:
            payload = json.loads(body)
        except Exception:
            self.send_response(400)
            self.end_headers()
            return

        # Acknowledge Meta immediately (must respond within 20s)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'EVENT_RECEIVED')

        # Process each lead in the payload
        try:
            for entry in payload.get('entry', []):
                for change in entry.get('changes', []):
                    if change.get('field') == 'leadgen':
                        lead_id = str(change.get('value', {}).get('leadgen_id', ''))
                        if lead_id:
                            process_lead(lead_id)
        except Exception as e:
            print(f'Error processing webhook: {e}')
