# ODL-980 follow-up — the bench's `/heartbeat` route, and refusals that drain

Card: `t_61e878a4` · Branch `odl/ODL-980-heartbeat-route` · Host: this HQ box
(Bench: `https://test.odile.fyi`, production: `https://odile.fyi`)
Measured: **2026-12-01, 09:46Z – 09:52Z** (UTC; every block below carries its own
stamp).

The live checkout is written `<checkout>` and the branch checkout
`<worktree>`; the box's own IPv4 is written `<box-ipv4>`. `tools/leak_scan.py`
reads `/root/<segment>` as a home path and a public address as an address, and
the publication gate scans this tree.

## 1. What was wrong, measured before the change

The parent card (`t_eec1716d`, `docs/evidence/odl-980-bench-freshness.md` §5)
measured a plain `GET https://test.odile.fyi/roadmap` answering **400** with a
tenant's heartbeat body on its request line, and `POST /heartbeat` answering
**405**. The cause was the bench block: it routed only `/seed` to `seed.py:8083`
and everything else to `app.py:8082`, and `app.py`'s `do_POST` answered `405`
for an unknown path **without reading the body**. Caddy kept the upstream
connection and reused it, so the leftover body became the next request line.

The same failure is reproduced here from the tree at `main` `aca74bd15ec8c524642ffc0f002ea9ce3544ab59`, with
this card's new test and **no** application change, at 2026-12-01T09:50:17Z:

```
$ git -C /var/tmp/odile-t_61e878a4/red-main rev-parse --short HEAD
aca74bd15ec8c524642ffc0f002ea9ce3544ab59
$ /usr/bin/python3 -m unittest tests.test_flow.Flow.test_a_refused_post_drains_its_body_before_the_next_request
...
<p>Message: Bad request syntax ('{"at": 1796115998, "facts": {"versions": {}},
"slug": "odl-probe1"}GET / HTTP/1.1').</p>
...
FAILED (failures=1)
```

Before the deploy the bench database had no heartbeat rows:

```
$ /usr/bin/python3 -c 'sqlite3 …'        # 2026-12-01T09:17Z, read-only
heartbeats 0
heartbeat_keys 0
```

## 2. The change

- `deploy/bench/bench.caddy` now carries production's two handlers from
  `deploy/seed/odile-seed.caddy` — `@odile_heartbeat path /heartbeat` and
  `@odile_heartbeat_health path /heartbeat/health` with `rewrite * /health` —
  pointed at a receiver of the bench's own on `127.0.0.1:8098`. The `8082`
  catch-all and the `8083` `/seed` route are unchanged.
- `deploy/bench/odile-bench-heartbeat.service.in` runs the same
  `scripts/heartbeat.py serve` production runs, with
  `--db /var/lib/odile-test/waitlist.db --host 127.0.0.1 --port 8098`. The
  deployer renders it with the other bench units, adds it to `UNIT_NAMES`
  (enable/start/restart/rollback), includes `8098` in the pre-write port guard,
  and `check_site_block()` refuses a block that lost either heartbeat handler.
- `app.py` drains a refused body before answering: the `405` branch reads what
  it understands and answers `Connection: close` when it cannot; the `413`
  branch closes the connection for an oversized body. The closed-`/register`
  path already did this; now no refusal can leave bytes on a kept-alive
  connection.

## 3. Acceptance 1 — a signed heartbeat answers the receiver's success code

Receiver health first, 2026-12-01T09:46:29Z:

```
$ curl -sS https://test.odile.fyi/heartbeat/health
{"heartbeats": 0, "ok": true, "service": "odile-heartbeat"}
```

A fresh slug, its key generated on this host (the private half never leaves
`/var/tmp`), posted at 2026-12-01T09:46:38Z:

```
$ /usr/bin/python3 scripts/heartbeat.py post --url https://test.odile.fyi/heartbeat \
    --body …/beat.json --key …/hb/heartbeat.key
{"at": 1796118389, "ok": true, "received_at": "2026-12-01T09:46:38Z", "slug": "odl-bt-f91888"}
```

## 4. Acceptance 2 — the row lands in the bench database

Read-only query of `/var/lib/odile-test/waitlist.db` at 2026-12-01T09:47:33Z:

```
rows:
{'id': 1, 'slug': 'odl-bt-f91888', 'at': 1796118389, 'received_at': '2026-12-01T09:46:38Z', 'n': 231}
{'id': 2, 'slug': 'odl-c56ea7',  'at': 1796118398, 'received_at': '2026-12-01T09:46:39Z', 'n': 201}
{'id': 3, 'slug': 'odl-bt-f11583', 'at': 1796118423, 'received_at': '2026-12-01T09:47:13Z', 'n': 236}
totals: heartbeats=3 heartbeat_keys=3
```

Row 2 is **the real bench guest** `odl-c56ea7` (the drill machine whose
heartbeat body was on the 400 in §1): one second after this card's synthetic
beat it posted for real, registered its key on first sight, and was stored —
the live symptom and the missing rows are both gone. Nothing was written to
`/var/lib/odile/waitlist.db` by the bench receiver.

The receiver's own log agrees, 2026-12-01T09:47:33Z:

```
$ journalctl -u odile-bench-heartbeat.service -n 8 --no-pager -o cat
Started odile-bench-heartbeat.service - Odile test bench heartbeat receiver (signed beats from bench guests).
heartbeat: receiver on http://127.0.0.1:8098/heartbeat; db /var/lib/odile-test/waitlist.db
2026-12-01T09:46:29Z heartbeat "GET /health HTTP/1.1" 200 -
2026-12-01T09:46:38Z heartbeat "POST /heartbeat HTTP/1.1" 200 -
2026-12-01T09:46:39Z heartbeat "POST /heartbeat HTTP/1.1" 200 -
2026-12-01T09:47:13Z heartbeat "POST /heartbeat HTTP/1.1" 200 -
2026-12-01T09:47:33Z heartbeat "GET /health HTTP/1.1" 200 -
```

## 5. Acceptance 3 — the POST and the next GET on one connection

One `curl` invocation, `--next` between the requests, at
2026-12-01T09:47:13Z. `connects=1` then `connects=0` proves the GET rode the
same client connection as the POST:

```
$ curl -sS -o /dev/null -w 'POST /heartbeat -> %{http_code} connects=%{num_connects}\n' \
    -X POST -H 'Content-Type: application/json' -H "X-Odile-Signature: $SIG" \
    --data-binary @beat2.json https://test.odile.fyi/heartbeat \
  --next -sS -o /dev/null -w 'GET /roadmap   -> %{http_code} connects=%{num_connects}\n' \
    https://test.odile.fyi/roadmap \
  --next -sS -o /dev/null -w 'GET /health    -> %{http_code} connects=%{num_connects}\n' \
    https://test.odile.fyi/health
POST /heartbeat -> 200 connects=1
GET /roadmap   -> 200 connects=0
GET /health    -> 200 connects=0
```

The same shape on the path that still reaches `app.py`, at
2026-12-01T09:47:20Z — an unknown POST is still `405`, and the next GET on the
connection is `200`, not the 400 of §1:

```
$ curl -sS -o /dev/null -w 'POST /not-a-route -> %{http_code} connects=%{num_connects}\n' \
    -X POST -H 'Content-Type: application/json' --data-binary @beat2.json \
    https://test.odile.fyi/not-a-route \
  --next -sS -o /dev/null -w 'GET /roadmap      -> %{http_code} connects=%{num_connects}\n' \
    https://test.odile.fyi/roadmap
POST /not-a-route -> 405 connects=1
GET /roadmap      -> 200 connects=0
```

## 6. The deploy converges, and production does not move

First apply, 2026-12-01T09:46:14Z (from `<worktree>`, the committed branch):

```
copy         /opt/odile-test/releases/35382741195c (479 file(s), 17,122,190 byte(s) from <worktree>)
point        /opt/odile-test/current -> releases/35382741195c (previous -> releases/f4527d9c3bd1; was releases/fc0c1fe576f7)
daemon-reload systemd units
restart      odile-bench (unit changed)
restart      odile-bench-seed (unit changed)
enable       odile-bench-heartbeat (enable --now)
backup       /etc/caddy/Caddyfile.bak-bench-20261201T094616Z
write        /etc/caddy/Caddyfile (# BEGIN odile-bench / # END odile-bench; test.odile.fyi)
validate     /etc/caddy/Caddyfile ok
restart      caddy (the bench block changed)
healthy      http://127.0.0.1:8082/health ok
page         https://test.odile.fyi/ 200 (the account site)
route        https://test.odile.fyi/seed 405 (POST only; GET is 405 by design)
page         https://odile.fyi/ 200 (production)
production   https://odile.fyi/ sha256=c8b0a250… (equal)
production   https://odile.fyi/roadmap sha256=13f76da8… (equal)
production   https://odile.fyi/attestation sha256=42cd9cc1… (equal)
production   odile.service NRestarts=0 (unchanged)
bench: deployed
```

Second apply, 2026-12-01T09:47:24Z — the convergence the card asks for:

```
same         /etc/systemd/system/odile-bench-heartbeat.service
same         /opt/odile-test/releases/35382741195c (479 file(s), 17,122,190 byte(s) from <worktree>)
same         /opt/odile-test/current -> releases/35382741195c
same         odile-bench-heartbeat enabled at boot
same         odile-bench-heartbeat active
same         /etc/caddy/Caddyfile (# BEGIN odile-bench / # END odile-bench; test.odile.fyi)
production   https://odile.fyi/ sha256=c8b0a250… (equal)
production   https://odile.fyi/roadmap sha256=13f76da8… (equal)
production   https://odile.fyi/attestation sha256=42cd9cc1… (equal)
production   odile.service NRestarts=0 (unchanged)
bench: nothing to do
```

An independent production probe at 2026-12-01T09:47:43Z repeated the three
sha256 values above (`c8b0a250…`, `13f76da8…`, `42cd9cc1…`), all `http=200`,
and `systemctl show` still answered `ActiveState=active Result=success
NRestarts=0` for `odile.service`.

## 7. The installed receiver and the deployed bytes

2026-12-01T09:47:33Z:

```
$ systemctl is-enabled odile-bench-heartbeat.service   -> enabled
$ systemctl is-active  odile-bench-heartbeat.service   -> active
$ systemctl show -p Result -p NRestarts -p MainPID odile-bench-heartbeat.service
MainPID=3328529
Result=success
NRestarts=0
$ ss -ltnp 'sport = :8098'
LISTEN 0 5 127.0.0.1:8098 0.0.0.0:* users:(("python3",pid=3328529,fd=7))
$ sha256sum /etc/systemd/system/odile-bench-heartbeat.service \
            /opt/odile-test/current/scripts/heartbeat.py <worktree>/scripts/heartbeat.py \
            /opt/odile-test/current/app.py <worktree>/app.py
5d147eb35148ca7499308bc7903a8dc48fc24fc167efb08ef041218feb8fa28a  /etc/systemd/system/odile-bench-heartbeat.service
51981cec8c7cff629ee7d5c6106c92ecf8ab0e8849b427d099f71e3c5d899cca  /opt/odile-test/current/scripts/heartbeat.py
51981cec8c7cff629ee7d5c6106c92ecf8ab0e8849b427d099f71e3c5d899cca  <worktree>/scripts/heartbeat.py
9fa28c9d133a2aeba4a46e63040517b9a20c737f23ae06651df019f64bde12ae  /opt/odile-test/current/app.py
9fa28c9d133a2aeba4a46e63040517b9a20c737f23ae06651df019f64bde12ae  <worktree>/app.py
```

The deployed block, read from `/etc/caddy/Caddyfile` at the same stamp:

```
# BEGIN odile-bench
test.odile.fyi {
	@seed path /seed
	handle @seed { reverse_proxy 127.0.0.1:8083 }

	@odile_heartbeat path /heartbeat
	handle @odile_heartbeat { reverse_proxy 127.0.0.1:8098 }

	@odile_heartbeat_health path /heartbeat/health
	handle @odile_heartbeat_health {
		rewrite * /health
		reverse_proxy 127.0.0.1:8098
	}

	handle { reverse_proxy 127.0.0.1:8082 }
}
# END odile-bench
```

(The live file carries the block's comments; the route lines above are copied
verbatim.)

## 8. The gate

`make check` in `<worktree>` at `72542b392438998f2e27e5596351d3b67ef5c6c8`, 2026-12-01T09:35Z:

```
Ran 3232 tests in 903.776s
...
claims lint: OK (27 file(s), 13 forbidden phrases)
brand lint: OK (26 surface(s), 21 allowed colours, 4 legacy-only)
make check: OK
```

The focused tests at the same head, 2026-12-01T09:50:22Z:

```
$ /usr/bin/python3 -m unittest \
    tests.test_flow.Flow.test_a_refused_post_drains_its_body_before_the_next_request \
    tests.test_flow.Flow.test_a_refused_post_too_large_to_drain_closes_the_connection \
    tests.test_bench_deploy
Ran 54 tests in 0.862s
OK
```

## 9. Reproducing this from the card alone

```sh
cd <worktree>                                   # odl/ODL-980-heartbeat-route @ 72542b392438998f2e27e5596351d3b67ef5c6c8
git status --short                              # empty
/usr/bin/python3 deploy/bench/deploy_bench.py --dry-run   # names the unit, the block, the restart
/usr/bin/python3 deploy/bench/deploy_bench.py              # bench: deployed (first run)
/usr/bin/python3 deploy/bench/deploy_bench.py              # bench: nothing to do (second run)

# a signed beat (the private half stays in /var/tmp)
/usr/bin/python3 scripts/heartbeat.py keygen --out /var/tmp/beat-key
# body: {"at": <now>, "facts": {"versions": {}}, "public_key": <heartbeat.pub>, "slug": "odl-bt-…"}
/usr/bin/python3 scripts/heartbeat.py post --url https://test.odile.fyi/heartbeat \
  --body /var/tmp/beat.json --key /var/tmp/beat-key/heartbeat.key
# → {"ok": true, …}

sqlite3 'file:/var/lib/odile-test/waitlist.db?mode=ro' \
  'select id, slug, at, received_at from heartbeats order by id desc limit 3'
curl -sS https://test.odile.fyi/heartbeat/health
```

## 10. What the next worker should know

- **The bench now has a receiver of its own on `127.0.0.1:8098`, writing
  `/var/lib/odile-test/waitlist.db`.** It is production's `scripts/heartbeat.py`
  with the bench's database, so the two stores cannot be confused by a path in
  this block; the receiver's `--db` is the only difference. A bench beat never
  reaches `/var/lib/odile/waitlist.db`.
- **Rows left in the live bench database:** three heartbeats and three keys —
  the card's two synthetic probes (`odl-bt-f91888`, `odl-bt-f11583`) and the
  real guest `odl-c56ea7`. The synthetic slugs are the card's own and are not
  tenant rows; deleting their two `heartbeat_keys` rows and their beats is
  safe if a later card wants a clean count. The real guest's key must stay.
- **The deploy currently serving the bench is this branch's release**
  (`/opt/odile-test/current -> releases/35382741195c`, 479 files). The parent
  card `t_eec1716d` is not merged to `main` at this head, so this deploy was
  run from `<worktree>`; production's `/var/lib/odile` state and its Caddyfile
  were measured equal before and after and `odile.service` did not restart.
- **The refusal rule is now in `app.py`:** a POST route that answers without
  reading its body must drain it first; an oversized or chunked body closes the
  connection. Two tests hold it (`tests/test_flow.py`), and the live
  `/not-a-route` probe above is the same shape through Caddy.
- **A concurrent worker's uncommitted work briefly appeared in this worktree
  during the red-test run** (`app.py`'s `read_session` ASCII fix and an
  untracked `tests/test_session_cookie.py`, at 2026-12-01T09:47:52Z). It was
  not this card's; the bytes were saved to
  `/var/tmp/odile-t_61e878a4/foreign-stash/` and the tree restored to `72542b392438998f2e27e5596351d3b67ef5c6c8`
  (`git status --short` empty, `app.py` sha256 equal to the deployed copy). If
  a card owns that session-cookie fix, its content is in that directory.
