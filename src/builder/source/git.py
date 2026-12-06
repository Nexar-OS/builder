from pathlib import Path
import shutil
from .source import Source
from dataclasses import dataclass
import subprocess

@dataclass
class GitSource(Source):
    branch: str | None = None
    commit: str | None = None
    depth: int | None = None
    dest_name: str | None = None

    def __post_init__(self) -> None:
        if not shutil.which("git"):
            raise RuntimeError("Tried to construct a GitSource without git installed.")

    def _dest(self, download_dir: Path) -> Path:
        return download_dir / (self.dest_name or self.name)

    def validate(self, download_dir: Path) -> bool | None:
        """Validate the file with its md5 checksum.

        Args:
            download_dir (Path): The directory the file was downloaded into

        Returns:
            bool | None: True if check was successful, None if no md5hash was given
        """
        repo = self._dest(download_dir)

        if not repo.is_dir() or not (repo / ".git").exists():
            return False
        
        # Check whether this repo is valid
        result = subprocess.run(
            [ "git", "-C", str(repo), "rev-parse", "--is-inside-work-tree" ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return False
        
        # Check requested commit
        if self.commit:
            result = subprocess.run(
                [ "git", "-C", str(repo), "rev-parse", "HEAD" ],
                capture_output=True,
                text=True,
            )

            return result.returncode == 0 and result.stdout.strip() == self.commit.strip()
        
        # Check requested branch
        if self.branch:
            result = subprocess.run(
                [ "git", "-C", str(repo), "branch", "--show-current" ],
                capture_output=True,
                text=True,
            )

            return result.returncode == 0 and result.stdout.strip() == self.branch.strip()

    def download(self, download_dir: Path):
        """Download the file into the download directory.

        Args:
            download_dir (Path): The directory for the file to be downloaded into.
        """
        dest = self._dest(download_dir)

        if dest.exists():
            shutil.rmtree(dest)
        
        # Build command
        cmd = [ "git", "clone", ]

        if self.depth:
            cmd.extend([ "--depth", str(self.depth) ])
        
        if self.branch:
            cmd.extend([ "--branch", self.branch ])
        
        cmd.extend([
            self.url,
            str(dest)
        ])

        subprocess.run(cmd, check=True)

        # Checkout to selected commit
        if self.commit:
            subprocess.run([ "git", "-C", str(dest), "checkout", self.commit ])