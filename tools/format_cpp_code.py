"""Run clang-format on the repository's C++ sources and headers."""

from concurrent.futures import ThreadPoolExecutor
import subprocess

if __package__:
    from . import _format_code as common
else:
    import _format_code as common


def format_cpp(settings, files):
    """Format C++ sources and headers in place with the workspace clang-format settings."""
    # xaver.clang-format uses language overrides, then the workspace style.
    style = (settings.get("clang-format.language.cpp.style")
             or settings.get("clang-format.style", "file"))
    fallback = (settings.get("clang-format.language.cpp.fallbackStyle")
                or settings.get("clang-format.fallbackStyle", "LLVM"))
    command = [settings.get("clang-format.executable", "clang-format"),
               f"-style={style}", f"-fallback-style={fallback}", "-i", "--"]

    def format_file(name):
        subprocess.run([*command, name], cwd=common.ROOT, check=True)

    with ThreadPoolExecutor(max_workers=common.JOBS) as workers:
        list(workers.map(format_file, files))


if __name__ == "__main__":
    common.main(format_cpp, {
        ".cc", ".cpp", ".cxx", ".c++", ".cppm", ".ixx",
        ".h", ".hh", ".hpp", ".hxx", ".h++", ".inl", ".ipp", ".tcc", ".tpp",
    })
