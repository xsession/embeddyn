import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()          # a helper process of a pool (hall estimates, tuning) is this program again: it works here and ends
    from embeddyn.frozen import let_others_find_their_libraries
    let_others_find_their_libraries()
    if sys.argv[1:] == ["--electron"]:
        from embeddyn.local.desktop import main

        raise SystemExit(main())

    from embeddyn.local.cli import main

    main()
