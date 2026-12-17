. "$XDG_CONFIG_HOME/lib/windowmanager.bash"

browser=${firefox_binary:-/usr/bin/firefox-esr}
pnames="${firefox_pnames:-firefox-esr x-www-browser iceweasel}"

firefox_is_started()
{
	verbose=$1
	quiet=-q
	if [ -n "$verbose" ]; then
		quiet=
	fi

	if ! processes_by_names $pnames | grep $quiet '.'; then
		return 1
	fi
	if [ -f "$XRE_PROFILE_PATH/.startup-incomplete" ]; then
		[ -n "$verbose" ] && ls -l "$XRE_PROFILE_PATH/.startup-incomplete"
		return 1
	fi

	processes_by_names firefox | while read pid; do
		windows_by_pid "$pid"
	done | grep $quiet '.'
	if [ $? -ne 0 ]; then
		return 1
	fi

	return 0
}

