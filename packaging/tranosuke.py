"""固めたデスクトップアプリ（PyInstaller）の入り口。

画面から始めた処理も同じ本体で動かす（tranosuke.job.start_job が --run-job <job.json> を付けて起動する）。
"""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--run-job" in sys.argv[1:]:
        from tranosuke.job import run_job_file

        sys.exit(run_job_file(sys.argv[sys.argv.index("--run-job") + 1]))

    from tranosuke.web.desktop import main

    main()
