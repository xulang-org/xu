# Release version management and local/remote server deployment targets.

release-version-prepare:
	PYTHON="$(PYTHON)" ./scripts/release/bump_version.sh "$(BUMP)"

release-version-sync:
	$(PYTHON) scripts/module_versions.py --sync-release

release-version-check:
	$(PYTHON) scripts/module_versions.py --check-release

# Local/server support is deliberately a thin wrapper around the deployment
# script. It never SSHes, uploads, installs system units, or reads server.md.
server-build-local:
	./scripts/deploy_xu_server.sh build-local

server-build-linux:
	./scripts/deploy_xu_server.sh build-linux

server-check-linux:
	./scripts/deploy_xu_server.sh check-linux

server-start:
	./scripts/deploy_xu_server.sh start

server-health:
	./scripts/deploy_xu_server.sh health

server-smoke-local:
	./scripts/deploy_xu_server.sh smoke-local

server-unit:
	./scripts/deploy_xu_server.sh systemd-unit

server-remote-check:
	./scripts/deploy_xu_remote.sh check

server-remote-deploy:
	./scripts/deploy_xu_remote.sh deploy

server-remote-status:
	./scripts/deploy_xu_remote.sh status

server-remote-health:
	./scripts/deploy_xu_remote.sh health

server-remote-smoke:
	./scripts/deploy_xu_remote.sh smoke

server-remote-restart:
	./scripts/deploy_xu_remote.sh restart

server-remote-stop:
	./scripts/deploy_xu_remote.sh stop

server-remote-rollback:
	./scripts/deploy_xu_remote.sh rollback
