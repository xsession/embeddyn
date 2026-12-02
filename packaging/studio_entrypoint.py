import sys

if __name__ == "__main__":
    if sys.argv[1:] == ["--electron"]:
        from embeddyn.local.desktop import main

        raise SystemExit(main())

    from embeddyn.local.cli import main

    main()
