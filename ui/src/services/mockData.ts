/**
 * Canonical mock dataset for the Ops Console.
 *
 * Ported from the design reference (option2_2.html) field-for-field so the
 * numbers, copy and derived percentages match exactly. This is the single
 * seam for demo data — `consoleApi.ts` is the only module that reads it.
 */
import type {
  CveDetail,
  CveHistoryEntry,
  Customer,
  NotificationItem,
  VersionExposureCell,
} from '@/types/domain'

export const MOCK_CVES: CveDetail[] = [
  {
    id: 'CVE-2026-31847',
    sev: 'critical',
    cvss: 9.6,
    kev: true,
    risk: 94,
    title: 'GlobalProtect gateway authentication bypass',
    file: 'panfw/globalprotect/gpsvc/auth.c',
    line: 142,
    detectedAt: '2026-09-13 02:14 UTC',
    elapsed: '3h 42m',
    impacted: 12847,
    patched: 10540,
    rollback: 42,
    secured: 10498,
    deploying: 2307,
    queued: 0,
    versions: ['11.0.1', '11.0.2', '11.1.0'],
    immediate: 3821,
    scheduled: 9026,
    xpath: '/config/devices/entry/vsys/entry/global-protect/portal',
    stages: {
      discover: { status: 'done', ts: '02:14', detail: 'AI-triaged · CVSS 9.6' },
      remediate: {
        status: 'done',
        ts: '02:41',
        detail: '+8/−4 · KG 89% · #8421',
        kgPct: 89,
        buildId: '#8421',
        jenkins: 'done',
      },
      deploy: { status: 'active', ts: '82%', detail: '10,540 / 12,847 · 42 rollbacks', progress: 82 },
      notify: { status: 'active', ts: '211', detail: 'delivered · 82% queue', progress: 41 },
    },
    aiAnalysis:
      'Signature verification is short-circuited when the SAML InResponseTo field matches the session ID. An attacker who captures a single session ID via traffic observation or MITM can craft an unsigned assertion that will be accepted as authenticated.',
    aiReasoning:
      "The bypass short-circuits signature verification when a client-controlled field matches a session ID. Fix moves saml_verify_signature ahead of the InResponseTo check so every assertion is validated against the trust bundle before session state is granted. Audit-log call added on verification failure to feed Panorama's threat-log pipeline. Estimated backport effort: 3 branches (11.0.x, 11.1.x, 12.0.x).",
  },
  {
    id: 'CVE-2026-31848',
    sev: 'high',
    cvss: 7.8,
    kev: false,
    risk: 71,
    title: 'Configd XML injection via SNMP trap parser',
    file: 'panmgmt/configd/xml_parse.c',
    line: 88,
    detectedAt: '2026-09-13 02:10 UTC',
    elapsed: '3h 46m',
    impacted: 4210,
    patched: 0,
    rollback: 0,
    secured: 0,
    deploying: 0,
    queued: 4210,
    versions: ['11.0.1', '11.0.2', '11.1.0', '10.2.5'],
    immediate: 840,
    scheduled: 3370,
    xpath: '/config/devices/entry/deviceconfig/system/snmp-setting',
    stages: {
      discover: { status: 'done', ts: '02:10', detail: 'AI-triaged · CWE-91' },
      remediate: {
        status: 'active',
        ts: '74%',
        detail: 'KG assertions 22/30 · Jenkins queued',
        kgPct: 74,
        buildId: '#8422',
        jenkins: 'building',
        progress: 74,
      },
      deploy: { status: 'pending', ts: '—', detail: 'waiting for publish' },
      notify: { status: 'pending', ts: '—', detail: '' },
    },
    aiAnalysis:
      "Configd's SNMP trap parser passes an unsanitized OID value directly into an XML sub-element name. A malicious upstream SNMP source can inject XML that alters the trap-handler configuration, potentially disabling logging or redirecting alerts.",
    aiReasoning:
      'Fix escapes OID and value fields before XML construction and validates trap source against the configured trap-server list. Adds parse-fail counter to threat log so poisoned traps surface as a defensive signal.',
  },
  {
    id: 'CVE-2026-31842',
    sev: 'high',
    cvss: 8.1,
    kev: false,
    risk: 78,
    title: 'HTTP/2 decoder heap overflow in App-ID engine',
    file: 'panfw/appid/decode/http2.c',
    line: 214,
    detectedAt: '2026-09-12 02:22 UTC',
    elapsed: '1d 15h',
    impacted: 7402,
    patched: 7402,
    rollback: 8,
    secured: 7394,
    deploying: 0,
    queued: 0,
    versions: ['11.0.2', '11.1.0'],
    immediate: 5820,
    scheduled: 1582,
    xpath: '/config/devices/entry/vsys/entry/application-decoder/http2',
    stages: {
      discover: { status: 'done', ts: 'D-1 02:22', detail: 'CVSS 8.1' },
      remediate: {
        status: 'done',
        ts: 'D-1 02:58',
        detail: '+12/−6 · KG 92% · #8404',
        kgPct: 92,
        buildId: '#8404',
        jenkins: 'done',
      },
      deploy: { status: 'warn', ts: '99.9%', detail: '7,394 / 7,402 · 8 rollbacks under review' },
      notify: { status: 'active', ts: '7,180', detail: 'delivering · 97% queue', progress: 97 },
    },
    aiAnalysis:
      'HTTP/2 frame decoder does not validate the sum of frame-length fields, allowing a crafted stream to overflow the reassembly buffer. Exploitable pre-auth on any port carrying decrypted HTTP/2 traffic.',
    aiReasoning:
      'Bound-checks the running frame-length total against the reassembly buffer and returns a decode error on overflow attempt. Adds application-decoder counter increment for defensive telemetry.',
  },
  {
    id: 'CVE-2026-31839',
    sev: 'critical',
    cvss: 9.2,
    kev: true,
    risk: 87,
    title: 'SSL decrypt cert-chain use-after-free',
    file: 'panfw/ssl/decrypt/cert_chain.c',
    line: 502,
    detectedAt: '2026-09-11 02:04 UTC',
    elapsed: '2d 16h',
    impacted: 9820,
    patched: 9482,
    rollback: 212,
    secured: 9270,
    deploying: 338,
    queued: 0,
    versions: ['10.2.3', '10.2.5', '11.0.1'],
    immediate: 2140,
    scheduled: 7680,
    xpath: '/config/devices/entry/vsys/entry/ssl-decrypt',
    stages: {
      discover: { status: 'done', ts: 'D-2 02:04', detail: 'CVSS 9.2 · KEV' },
      remediate: {
        status: 'done',
        ts: 'D-2 02:39',
        detail: '+18/−9 · KG 86% · #8388',
        kgPct: 86,
        buildId: '#8388',
        jenkins: 'done',
      },
      deploy: { status: 'warn', ts: '96.6%', detail: '9,482 / 9,820 · 212 rollbacks · escalated' },
      notify: { status: 'done', ts: 'D-2 10:15', detail: 'advisory + hold sent' },
    },
    aiAnalysis:
      'Certificate chain object is freed while a co-scheduled worker still references the leaf certificate, producing a use-after-free under high SSL-decrypt session load.',
    aiReasoning:
      'Introduces reference-counted release of chain nodes and defers free() until all worker references are dropped. Slight perf cost measured at 0.3% CPU on PA-5410; deemed acceptable for the safety win.',
  },
]

/** Device-level flavor used only to seed "Device" hits in global search. */
export interface DeviceSeed {
  sn: string
  host: string
  model: string
  site: string
  ver: string
  cve: string
  sev: CveDetail['sev']
  reason: string
  detail: string
  age: string
}

export const DEVICE_SEED: DeviceSeed[] = [
  { sn: '013101007712', host: 'fw-lax-edge-11', model: 'PA-3410', site: 'LAX-DC1', ver: '11.0.2', cve: 'CVE-2026-31847', sev: 'critical', reason: 'Rollback triggered', detail: 'assertion gpsvc.session_recycle failed', age: '6m' },
  { sn: '013101008022', host: 'fw-sfo-dc-02', model: 'PA-5410', site: 'SFO-DC2', ver: '11.0.2', cve: 'CVE-2026-31839', sev: 'critical', reason: 'Rollback triggered', detail: 'sslmgr.chain_uaf_regression', age: '11m' },
  { sn: '013101010722', host: 'fw-dfw-dc-01', model: 'PA-5410', site: 'DFW-DC1', ver: '11.0.2', cve: 'CVE-2026-31847', sev: 'critical', reason: 'Pre-check failed', detail: 'device unreachable via MCP', age: '22m' },
  { sn: '013101006418', host: 'fw-fra-edge-04', model: 'PA-3410', site: 'FRA-Edge', ver: '11.0.1', cve: 'CVE-2026-31847', sev: 'critical', reason: 'Rollback triggered', detail: 'assertion gpsvc.session_recycle failed', age: '31m' },
  { sn: '013101009104', host: 'fw-tyo-edge-01', model: 'PA-1410', site: 'TYO-Edge', ver: '11.1.0', cve: 'CVE-2026-31848', sev: 'high', reason: 'Scheduled tier', detail: 'awaiting Sat 02:00 UTC window', age: '1h' },
  { sn: '013101011240', host: 'fw-gru-dc-02', model: 'PA-3410', site: 'GRU-DC1', ver: '11.0.1', cve: 'CVE-2026-31842', sev: 'high', reason: 'Post-check warn', detail: '1 assertion flapping · under review', age: '1h 12m' },
  { sn: '013101011512', host: 'fw-cdg-edge-08', model: 'PA-1410', site: 'CDG-Edge', ver: '11.0.2', cve: 'CVE-2026-31839', sev: 'critical', reason: 'Rollback triggered', detail: 'sslmgr.chain_uaf_regression', age: '1h 24m' },
  { sn: '013101012004', host: 'fw-syd-dc-11', model: 'PA-3410', site: 'SYD-DC1', ver: '11.0.2', cve: 'CVE-2026-31847', sev: 'critical', reason: 'Notify failed', detail: 'customer webhook 5xx · retry queued', age: '1h 40m' },
  { sn: '013101013188', host: 'fw-bom-edge-05', model: 'PA-3410', site: 'BOM-Edge', ver: '11.1.0', cve: 'CVE-2026-31848', sev: 'high', reason: 'Scheduled tier', detail: 'awaiting Sat 02:00 UTC window', age: '2h' },
  { sn: '013101013990', host: 'fw-mad-dc-03', model: 'PA-3410', site: 'MAD-DC1', ver: '11.0.1', cve: 'CVE-2026-31839', sev: 'critical', reason: 'Rollback triggered', detail: 'sslmgr.chain_uaf_regression', age: '2h 15m' },
  { sn: '013101014477', host: 'fw-yyz-edge-02', model: 'PA-1410', site: 'YYZ-Edge', ver: '11.1.0', cve: 'CVE-2026-31842', sev: 'high', reason: 'Post-check warn', detail: '1 assertion flapping · under review', age: '2h 40m' },
  { sn: '013101015101', host: 'fw-sin-edge-07', model: 'PA-1410', site: 'SIN-Edge', ver: '11.1.0', cve: 'CVE-2026-31847', sev: 'critical', reason: 'Notify failed', detail: 'customer webhook 5xx · retry queued', age: '3h' },
]

const MEDIUM_TITLES = [
  'NAT rule bypass via IPv6 fragment', 'Weak RNG in inter-vsys session id', 'GlobalProtect portal banner XSS',
  'Configd audit log missing sanitization', 'Panorama CLI history writes secrets', 'Threat log rotate race',
  'URL-filter cache eviction disclosure', 'GP client sends telemetry in cleartext', 'Panorama HA sync uses fixed nonce',
  'AppID cache mislabels TLS traffic under load', 'User-ID group query timeout leak', 'Log-forwarder retries leak credentials',
  'OSPF LSA parser divide-by-zero', 'BGP peer keepalive uninit read', 'IPsec IKEv2 rekey memory leak',
  'DHCP relay handles overflowed option 82', 'SSL decrypt bypasses SNI check on retry', 'Interface counter overflow log corruption',
  'Web UI form leaks session id in Referer', 'Panorama plugin loader path traversal', 'Configd XPath filter timing side-channel',
  'GP MDM check bypass with crafted UUID', 'SNMP v3 auth key derivation weakness',
]
const LOW_TITLES = [
  'Verbose banner in mgmt SSH', 'Password-complexity policy default too lenient', 'Web UI reveals build number in HTTP header',
  'GP client caches user hint on disk', 'AppID log includes L7 fields when opted-out', 'Panorama backup lacks integrity checksum',
  'Configd rate limit not enforced on read-only ops', 'SNMP walk exposes uptime beyond need', 'URL filter categories default too permissive',
  'Log query CLI leaks tenant id in prompt', 'GP portal robots.txt exposes internal URL', 'Threat log timestamp uses local TZ inconsistently',
  'IPsec tunnel MTU discovery verbose logs', 'DNS proxy caches NXDOMAIN too long', 'User-ID XML-API rate limit weak',
  'Panorama plugin registry lacks signature check', 'Configd tab-completion enumerates secrets', 'Session log columns not redactable by default',
]

/** 90-day CVE history — powers the Severity Mix drill-down modal. */
export const CVE_HISTORY: CveHistoryEntry[] = [
  { id: 'CVE-2026-31847', sev: 'critical', cvss: 9.6, kev: true, title: 'GlobalProtect gateway authentication bypass', status: 'active', date: '2026-09-13' },
  { id: 'CVE-2026-31839', sev: 'critical', cvss: 9.2, kev: true, title: 'SSL decrypt cert-chain use-after-free', status: 'active', date: '2026-09-11' },
  { id: 'CVE-2026-31805', sev: 'critical', cvss: 9.4, kev: true, title: 'Panorama log-collector auth bypass', status: 'secured', date: '2026-09-09' },
  { id: 'CVE-2026-31712', sev: 'critical', cvss: 9.1, kev: false, title: 'User-ID agent kerberos ticket forgery', status: 'secured', date: '2026-08-27' },
  { id: 'CVE-2026-31848', sev: 'high', cvss: 7.8, kev: false, title: 'Configd XML injection via SNMP trap parser', status: 'active', date: '2026-09-13' },
  { id: 'CVE-2026-31842', sev: 'high', cvss: 8.1, kev: false, title: 'HTTP/2 decoder heap overflow (App-ID)', status: 'active', date: '2026-09-12' },
  { id: 'CVE-2026-31792', sev: 'high', cvss: 8.4, kev: false, title: 'WildFire cache poisoning via crafted sample', status: 'secured', date: '2026-09-08' },
  { id: 'CVE-2026-31771', sev: 'high', cvss: 7.9, kev: false, title: 'User-ID XFF parser out-of-bounds read', status: 'secured', date: '2026-09-06' },
  { id: 'CVE-2026-31702', sev: 'high', cvss: 8.2, kev: false, title: 'URL-filter category cache TOCTOU escalation', status: 'secured', date: '2026-09-01' },
  { id: 'CVE-2026-31688', sev: 'high', cvss: 7.6, kev: false, title: 'Threat-log parser stack overflow via IPv6 EH', status: 'secured', date: '2026-08-24' },
  { id: 'CVE-2026-31659', sev: 'high', cvss: 8.5, kev: false, title: 'SSL forward-proxy handshake NULL deref', status: 'secured', date: '2026-08-19' },
  { id: 'CVE-2026-31641', sev: 'high', cvss: 7.7, kev: false, title: 'CLI privilege escalation via crafted alias', status: 'secured', date: '2026-08-14' },
  { id: 'CVE-2026-31612', sev: 'high', cvss: 8.0, kev: false, title: 'Panorama log-forwarding uses weak cipher default', status: 'secured', date: '2026-08-05' },
  { id: 'CVE-2026-31588', sev: 'high', cvss: 7.5, kev: false, title: 'GP portal SAML request cache leak', status: 'secured', date: '2026-07-28' },
  { id: 'CVE-2026-31547', sev: 'high', cvss: 8.3, kev: false, title: 'Panorama commit-all race condition', status: 'secured', date: '2026-07-19' },
  ...Array.from({ length: 23 }, (_, i) => ({
    id: `CVE-2026-31${450 + i}`,
    sev: 'medium' as const,
    cvss: Number((5 + Math.random() * 1.8).toFixed(1)),
    kev: false,
    title: MEDIUM_TITLES[i],
    status: 'secured' as const,
    date: `2026-${String(7 + Math.floor(i / 12)).padStart(2, '0')}-${String(1 + ((i * 3) % 27)).padStart(2, '0')}`,
  })),
  ...Array.from({ length: 18 }, (_, i) => ({
    id: `CVE-2026-31${380 + i}`,
    sev: 'low' as const,
    cvss: Number((1 + Math.random() * 2.5).toFixed(1)),
    kev: false,
    title: LOW_TITLES[i],
    status: 'secured' as const,
    date: `2026-${String(6 + Math.floor(i / 9)).padStart(2, '0')}-${String(1 + ((i * 3) % 27)).padStart(2, '0')}`,
  })),
]

export const MOCK_SEVERITY_MIX = { critical: 4, high: 11, medium: 23, low: 18 }

export const MOCK_TREND = {
  avgFalsePositiveRate: 12.7,
  points: (
    [
      [0, 1, 3], [1, 2, 2], [0, 1, 4], [0, 3, 3], [2, 2, 5], [1, 4, 2], [0, 2, 4],
      [1, 1, 3], [0, 3, 2], [0, 2, 4], [3, 1, 3], [1, 3, 2], [0, 2, 5], [2, 0, 0],
    ] as const
  ).map(([critical, high, medium], i) => ({ label: `N-${13 - i}`, critical, high, medium })),
}

export const CUSTOMERS: Customer[] = [
  { name: 'Umbrella Health', region: 'AMER', fws: 4500, secured: 4148, exposed: 320, airgap: 32, threats: 3, tier: 'Enterprise' },
  { name: 'Massive Dynamic', region: 'AMER', fws: 3600, secured: 3320, exposed: 260, airgap: 20, threats: 0, tier: 'Enterprise' },
  { name: 'Acme Corp', region: 'AMER', fws: 3200, secured: 2945, exposed: 240, airgap: 15, threats: 3, tier: 'Enterprise' },
  { name: 'Stark Industries', region: 'EMEA', fws: 2800, secured: 2580, exposed: 195, airgap: 25, threats: 2, tier: 'Enterprise' },
  { name: 'Globex Industries', region: 'EMEA', fws: 2100, secured: 1908, exposed: 180, airgap: 12, threats: 2, tier: 'Enterprise' },
  { name: 'Initech Systems', region: 'AMER', fws: 1850, secured: 1720, exposed: 120, airgap: 10, threats: 1, tier: 'Commercial' },
  { name: 'Cyberdyne Systems', region: 'APAC', fws: 1600, secured: 1502, exposed: 90, airgap: 8, threats: 0, tier: 'Commercial' },
  { name: 'Wayne Enterprises', region: 'AMER', fws: 1200, secured: 1155, exposed: 40, airgap: 5, threats: 0, tier: 'Enterprise' },
  { name: 'Tyrell Corp', region: 'APAC', fws: 900, secured: 844, exposed: 50, airgap: 6, threats: 1, tier: 'Commercial' },
]

/** Aggregate figures the reference's KPI hero and drill-downs use directly. */
export const FLEET_TOTALS = {
  totalDevices: 828153,
  reachableViaMcp: 776401,
  airGapped: 51752,
  exposedDevices: 6855,
  autoPatched: 27424,
  totalImpacted: 34279,
  /** Long-tail customers not in the top-9 table, for the drill-down "Other N" row. */
  otherCustomersExposed: 118,
  otherCustomersPatched: 122,
}

/** Version × severity exposure grid — the heatmap's exact cell styling. */
export const VERSION_EXPOSURE: (VersionExposureCell & { bg: string; textOnDark?: boolean })[] = [
  { version: '11.1.0', sev: 'critical', count: 4102, bg: 'rgba(244,63,94,.55)', textOnDark: true },
  { version: '11.1.0', sev: 'high', count: 2041, bg: 'rgba(251,146,60,.35)' },
  { version: '11.1.0', sev: 'medium', count: 1220, bg: 'rgba(251,191,36,.20)' },
  { version: '11.1.0', sev: 'low', count: 340, bg: 'rgba(34,211,238,.15)' },
  { version: '11.0.2', sev: 'critical', count: 5884, bg: 'rgba(244,63,94,.75)', textOnDark: true },
  { version: '11.0.2', sev: 'high', count: 3102, bg: 'rgba(251,146,60,.45)' },
  { version: '11.0.2', sev: 'medium', count: 1842, bg: 'rgba(251,191,36,.25)' },
  { version: '11.0.2', sev: 'low', count: 640, bg: 'rgba(34,211,238,.20)' },
  { version: '11.0.1', sev: 'critical', count: 2861, bg: 'rgba(244,63,94,.40)' },
  { version: '11.0.1', sev: 'high', count: 1540, bg: 'rgba(251,146,60,.25)' },
  { version: '11.0.1', sev: 'medium', count: 920, bg: 'rgba(251,191,36,.15)' },
  { version: '11.0.1', sev: 'low', count: 210, bg: 'rgba(34,211,238,.10)' },
  { version: '10.2.x', sev: 'critical', count: 120, bg: 'rgba(244,63,94,.15)' },
  { version: '10.2.x', sev: 'high', count: 420, bg: 'rgba(251,146,60,.15)' },
  { version: '10.2.x', sev: 'medium', count: 600, bg: 'rgba(251,191,36,.10)' },
  { version: '10.2.x', sev: 'low', count: 180, bg: 'rgba(34,211,238,.08)' },
]

export const NOTIFICATIONS: NotificationItem[] = [
  { id: 'n1', level: 'crit', icon: 'alert-octagon', title: 'New CVE surfaced · CVE-2026-31847', msg: 'GlobalProtect gateway auth bypass · CVSS 9.6 · CISA KEV', time: '2m ago', route: '/cve/CVE-2026-31847', unread: true },
  { id: 'n2', level: 'crit', icon: 'rotate-ccw', title: 'Rollback triggered · fw-lax-edge-11', msg: 'gpsvc.session_recycle assertion failed · CVE-2026-31847', time: '6m ago', route: '/customer/acme-corp', unread: true },
  { id: 'n3', level: 'crit', icon: 'rotate-ccw', title: 'Rollback triggered · fw-sfo-dc-02', msg: 'sslmgr.chain_uaf_regression · CVE-2026-31839', time: '11m ago', route: '/cve/CVE-2026-31839', unread: true },
  { id: 'n4', level: 'crit', icon: 'x-circle', title: 'Pre-check failed · fw-dfw-dc-01', msg: 'Device unreachable via MCP · patch queued', time: '22m ago', route: '/customer/acme-corp', unread: true },
  { id: 'n5', level: 'notable', icon: 'alert-triangle', title: 'Post-check warning · fw-gru-dc-02', msg: '1 assertion flapping · CVE-2026-31842 · under QA review', time: '1h ago', route: '/cve/CVE-2026-31842', unread: true },
  { id: 'n6', level: 'notable', icon: 'clock', title: 'Scheduled tier reminder', msg: 'CVE-2026-31848 deploy window opens Sat 02:00 UTC · 4,210 devices', time: '1h ago', route: '/cve/CVE-2026-31848', unread: true },
  { id: 'n7', level: 'notable', icon: 'mail-warning', title: 'Notify retry · Umbrella Health webhook', msg: '3 deliveries pending · SIEM endpoint returning 5xx', time: '1h 40m ago', route: '/customer/umbrella-health', unread: true },
  { id: 'n8', level: 'info', icon: 'check-circle-2', title: 'Patch published · PATCH-2026-31842-01', msg: 'Jenkins #8404 → update-server · rollout starting', time: 'D-1', route: '/cve/CVE-2026-31842', unread: false },
  { id: 'n9', level: 'info', icon: 'sparkles', title: 'AI patch generated · CVE-2026-31848', msg: 'KG coverage 74% · 22/30 assertions written', time: '3h ago', route: '/cve/CVE-2026-31848', unread: false },
  { id: 'n10', level: 'info', icon: 'bell-ring', title: '211 customer notifications delivered', msg: 'CVE-2026-31847 rollout · 99.1% delivery rate', time: '3h ago', route: '/cve/CVE-2026-31847', unread: false },
  { id: 'n11', level: 'notable', icon: 'user-check', title: 'Approval requested · high blast-radius', msg: 'CVE-2026-31848 patch will touch 4,210 devices · awaiting sign-off', time: '3h ago', route: '/settings', unread: false },
  { id: 'n12', level: 'info', icon: 'radar', title: 'Nightly scan #4,182 running', msg: '18,204 / 29,610 files · 2 findings so far', time: 'just now', route: '/', unread: false },
]
