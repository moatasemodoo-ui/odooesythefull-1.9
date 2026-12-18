# tools/ — bundled copy of the provisioning CLI (panel button)

`provision_tenant.py` + `packages.json` here are a COPY of
`tools/saas/provision_tenant.py` + `tools/saas/packages.json` from the
repo root. They are bundled inside the module because the panel
"تجهيز من اللوحة" (Provision from the panel) button launches the CLI
as a detached background process from inside the web container, and
the repo-root `tools/` directory is NOT mounted into that container.

KEEP IN SYNC: any change to the repo-root CLI (new argument, new
package, new step) must be copied here, and vice versa. The only
intentional difference is the `--provider-password` argument (the
panel button generates the provider password first, stores it on the
tenant record, and passes it in; the CLI generates one itself when
the argument is empty — so manual CLI use is unchanged).
