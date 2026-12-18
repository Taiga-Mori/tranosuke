"""固めたデスクトップアプリ（PyInstaller）の入り口。

キューのワーカーも同じ本体を使う（tranosuke.job_queue.start_worker が --queue-worker を付けて起動する）。
"""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--queue-worker" in sys.argv[1:]:
        from tranosuke.config import initialize_app
        from tranosuke.job_queue import run_queue

        initialize_app()
        run_queue()
        sys.exit(0)

    from tranosuke.web.desktop import main

    main()
