"""固めたデスクトップアプリ（PyInstaller）の入り口。

起動のしかた（窓・--run-job・--alignment-worker・--self-test・--serve）は tranosuke.web.desktop.main が決める。
"""
import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from tranosuke.web.desktop import main

    main()
