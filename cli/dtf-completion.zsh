#compdef dtf

_dtf() {
    local -a commands
    commands=(
        'scan:Scan cache directories and report sizes'
        'clean:Clean selected caches'
        'status:Show disk and cache overview'
    )

    local -a global_opts
    global_opts=(
        '--version[Show version]'
        '--tui[Launch curses TUI]'
        '--textual[Launch Textual rich TUI]'
        '--apm[Report results to CCEM APM]'
        '--help[Show help]'
    )

    _arguments -C \
        $global_opts \
        '1: :->command' \
        '*:: :->args'

    case $state in
        command)
            _describe 'command' commands
            ;;
        args)
            case $words[1] in
                scan)
                    _arguments \
                        '--json[JSON output]' \
                        '--severity[Max severity]:severity:(safe cautious dangerous)' \
                        '--tags[Filter by tags]:tags:'
                    ;;
                clean)
                    _arguments \
                        '--dry-run[Show what would be deleted]' \
                        '--force[Actually delete files]' \
                        '--severity[Max severity to clean]:severity:(safe cautious dangerous)' \
                        '--json[JSON output]' \
                        '--categories[Only clean these categories]:categories:' \
                        '--workers[Max parallel workers]:workers:'
                    ;;
                status)
                    ;;
            esac
            ;;
    esac
}

_dtf "$@"
