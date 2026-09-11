# vuln-scanner

Nightly Vulnerability Scanner.

Runs on a schedule against the PAN-OS repository and surfaces CVEs directly in source code. Scan output is handed to `patch-generator` for contextualized remediation. Every discovered CVE is pushed to the dashboard, flipping the perimeter state to **RED**.
