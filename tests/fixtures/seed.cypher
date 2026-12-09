// A small synthetic graph with the D1 schema: every label and relationship type, with each
// endpoint pair the schema allows. It is for tests and the walking skeleton, not the benchmark.
//
// INC-88 has no CAUSED_BY edge: its cause has to be found through the config that session-cache
// reads. INC-91 states its cause directly.

CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE;

// Full-text search for anchors that the question describes rather than names (D-024)
CREATE FULLTEXT INDEX entity_text IF NOT EXISTS FOR (n:Entity) ON EACH [n.name, n.title, n.summary, n.key];

CREATE
  (:Entity:Service {id: 'svc-checkout', name: 'checkout-api', tier: 0, repo: 'shop/checkout', summary: 'Takes orders'}),
  (:Entity:Service {id: 'svc-cache', name: 'session-cache', tier: 1, repo: 'shop/session-cache', summary: 'Stores signed-in sessions'}),
  (:Entity:Service {id: 'svc-auth', name: 'auth-service', tier: 0, repo: 'shop/auth', summary: 'Issues tokens'}),
  (:Entity:Service {id: 'svc-search', name: 'search-api', tier: 2, repo: 'shop/search', summary: 'Product search'}),
  (:Entity:Config {id: 'cfg-jwt-ttl', key: 'jwt_ttl', value: '900s', prev_value: '60s', updated_at: '2026-11-29T06:00:00Z'}),
  (:Entity:Config {id: 'cfg-search-timeout', key: 'search_timeout', value: '200ms', prev_value: '2000ms', updated_at: '2026-12-02T09:00:00Z'}),
  (:Entity:PR {id: 'pr-412', number: 412, title: 'Reduce auth token TTL', author: 'dev-a', merged_at: '2026-11-28T10:00:00Z'}),
  (:Entity:PR {id: 'pr-415', number: 415, title: 'Raise auth token TTL to the floor', author: 'dev-b', merged_at: '2026-11-29T06:00:00Z'}),
  (:Entity:PR {id: 'pr-420', number: 420, title: 'Tighten search timeout', author: 'dev-c', merged_at: '2026-12-02T09:00:00Z'}),
  (:Entity:Incident {id: 'INC-88', sev: 'SEV-1', summary: '504 spike at checkout', occurred_at: '2026-11-29T02:00:00Z', status: 'resolved'}),
  (:Entity:Incident {id: 'INC-91', sev: 'SEV-3', summary: 'Empty search results', occurred_at: '2026-12-02T11:00:00Z', status: 'open'}),
  (:Entity:ADR {id: 'ADR-004', title: 'Short-lived tokens', status: 'superseded', rule_text: 'Auth TTL must stay <= 300s', decided_at: '2026-03-02'}),
  (:Entity:ADR {id: 'ADR-009', title: 'Auth TTL floor', status: 'accepted', rule_text: 'Auth TTL must stay >= 900s', decided_at: '2026-08-14'}),
  (:Entity:ADR {id: 'ADR-011', title: 'Checkout availability', status: 'accepted', rule_text: 'Checkout must stay at 99.9% availability', decided_at: '2026-09-01'}),
  (:Entity:Team {id: 'team-payments', name: 'Payments Team', oncall_channel: '#payments-oncall'}),
  (:Entity:Team {id: 'team-platform', name: 'Platform Team', oncall_channel: '#platform-oncall'});

UNWIND [
  ['svc-checkout', 'svc-cache', 'http'],
  ['svc-checkout', 'svc-auth', 'grpc'],
  ['svc-search', 'svc-auth', 'grpc']
] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:DEPENDS_ON {protocol: row[2]}]->(b);

UNWIND [
  ['pr-412', 'cfg-jwt-ttl', '3600s -> 60s'],
  ['pr-415', 'cfg-jwt-ttl', '60s -> 900s'],
  ['pr-420', 'cfg-search-timeout', '2000ms -> 200ms'],
  ['pr-420', 'svc-search', 'use the new timeout']
] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:MODIFIED {diff: row[2]}]->(b);

UNWIND [['svc-cache', 'cfg-jwt-ttl'], ['svc-search', 'cfg-search-timeout']] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:READS]->(b);

UNWIND [['INC-88', 'svc-checkout'], ['INC-91', 'svc-search']] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:AFFECTED]->(b);

UNWIND [['INC-91', 'pr-420'], ['INC-91', 'cfg-search-timeout']] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:CAUSED_BY]->(b);

MATCH (a:Entity {id: 'INC-88'}), (b:Entity {id: 'pr-415'})
CREATE (a)-[:RESOLVED_BY]->(b);

UNWIND [['ADR-004', 'cfg-jwt-ttl'], ['ADR-009', 'cfg-jwt-ttl'], ['ADR-011', 'svc-checkout']] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:GOVERNS]->(b);

MATCH (a:Entity {id: 'ADR-009'}), (b:Entity {id: 'ADR-004'})
CREATE (a)-[:SUPERSEDES]->(b);

UNWIND [
  ['team-payments', 'svc-checkout'],
  ['team-platform', 'svc-cache'],
  ['team-platform', 'svc-auth'],
  ['team-platform', 'svc-search']
] AS row
MATCH (a:Entity {id: row[0]}), (b:Entity {id: row[1]})
CREATE (a)-[:OWNS]->(b);
