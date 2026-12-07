# Credits

No upstream source code is copied into this repository. Clones under `upstream/` are gitignored reference.

| Component | Use | Licence | Source |
|---|---|---|---|
| xenoeye | NetFlow collector, built from a pinned commit inside our Docker build | ISC | https://github.com/vmxdev/xenoeye |
| LibreNMS | Studied only. Not run, not copied | GPL-3.0 | https://github.com/librenms/librenms |
| TimescaleDB | Database, official image. We use hypertables only | Apache-2.0 core; image also contains Timescale License features | https://github.com/timescale/timescaledb |
| PostgreSQL | Inside the TimescaleDB image; `psql` in the xenoeye image | PostgreSQL Licence | https://www.postgresql.org |
| Grafana | Dashboards, official image, unmodified | AGPL-3.0 | https://github.com/grafana/grafana |
| net-snmp, softflowd, iperf3, iproute2 | Debian packages in the virtual node and poller | BSD-style (net-snmp, softflowd, iperf3), GPL-2.0 (iproute2) | Debian |
| numpy, scipy | Models | BSD-3-Clause | |
| psycopg | Database driver, used as a library | LGPL-3.0 | |
| PyYAML, pytest | Config, tests | MIT | |

Licences other than xenoeye and LibreNMS (read from the clones) are stated from general knowledge and have
not been checked against the shipped packages.

No conflict with MIT for our code: nothing GPL or AGPL is copied, modified or linked into it.

## Team

- Faculty in charge: `<to be filled>`
- Students: `<to be filled>`
- Project dates: `<to be filled>`
