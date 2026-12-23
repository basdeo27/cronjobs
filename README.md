# cronjobs

Keep each job's script, dependencies and generated files in its own directory.
Add a separate YAML file under `.github/workflows/` for each schedule and set
`defaults.run.working-directory` to the job's directory.

## Brentford ticket calendar

GitHub Actions runs daily at 06:17 UTC or manually from the Actions tab.
The workflow reads the `TICKET_CALENDAR_USERS_JSON` secret and writes
`ticketCalendar/docs/tickets.ics`.

Run `bash publish.sh` from the repository root for initial deployment.
It creates a public cronjobs repository, loads one profile from the ignored
`ticketCalendar/users.json`, and prints the public subscription URL.
Run it again after changing the local membership settings to update the secret.
