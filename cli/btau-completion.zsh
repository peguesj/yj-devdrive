#compdef btau

_btau() {
    local -a commands
    commands=(
        'discover:List volumes and 900DEVELOPER status'
        'backup:Backup a volume to sparseimage'
        'migrate:Migrate a project to devdrive'
        'status:Show backup ages, space, health'
        'restore:Restore from backup'
        'devdrive:DevDrive management commands'
    )

    local -a devdrive_commands
    devdrive_commands=(
        'mount:Mount unified 900DEVELOPER'
        'unmount:Unmount devdrive'
        'rebuild:Rescan and rebuild forest'
        'status:Show forest health'
        'list:List all projects across devdrives'
    )

    _arguments -C \
        '--help[Show help]' \
        '--version[Show version]' \
        '1: :->command' \
        '*:: :->args'

    case $state in
        command)
            _describe 'command' commands
            ;;
        args)
            case $words[1] in
                backup)
                    _arguments \
                        '1:volume name:' \
                        '--dry-run[Show what would be backed up]' \
                        '--verbose[Verbose output]' \
                        '--incremental[Incremental backup (default)]'
                    ;;
                migrate)
                    _arguments \
                        '1:project path:_files -/' \
                        '--target[Target volume]:volume:' \
                        '--dry-run[Show what would happen]'
                    ;;
                restore)
                    _arguments \
                        '1:backup id:' \
                        '--target[Restore target]:path:_files -/'
                    ;;
                devdrive)
                    _arguments -C \
                        '1: :->dvcmd' \
                        '*:: :->dvargs'
                    case $state in
                        dvcmd)
                            _describe 'devdrive command' devdrive_commands
                            ;;
                    esac
                    ;;
            esac
            ;;
    esac
}

_btau "$@"
