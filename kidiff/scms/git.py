import time
import os
import shutil
import sys
import settings
from scms.generic import scm as generic_scm


class scm(generic_scm):

    @staticmethod
    def get_boards(kicad_pcb_path, repo_path, kicad_project_dir, board_filename, commit1, commit2):
        """Given two git artifacts, write out two kicad_pcb files to their respective
        directories (named after the artifact). Returns the date and time of both commits"""

        if commit1 == "local":
            commit1 = board_filename

        if commit2 == "local":
            commit2 = board_filename

        if not commit1 == board_filename:
            artifact1 = commit1.split(" ")[0]
        else:
            artifact1 = "local"
            commit1 = board_filename

        if not commit2 == board_filename:
            artifact2 = commit2.split(" ")[0]
        else:
            artifact2 = "local"
            commit2 = board_filename

        # Using this to fix the path when there is no subproject
        prj_path = kicad_project_dir + "/"
        if kicad_project_dir == ".":
            prj_path = ""

        if (not commit1 == board_filename) and (not commit2 == board_filename):
            cmd = ["git", "diff", "--name-only", artifact1, artifact2, "."]

            stdout, stderr = settings.run_cmd(repo_path, cmd)
            changed = (prj_path + board_filename) in stdout

            if not changed:
                print("\nThere is no difference in .kicad_pcb file in selected commits")
                return

        outputDir1 = os.path.join(
            settings.output_dir, artifact1
        )
        if not os.path.exists(outputDir1):
            os.makedirs(outputDir1)

        outputDir2 = os.path.join(
            settings.output_dir, artifact2
        )
        if not os.path.exists(outputDir2):
            os.makedirs(outputDir2)

        board_subpath = os.path.join(prj_path, board_filename)

        if not commit1 == board_filename:
            gitArtifact1 = ["git", "show", artifact1 + ":" + board_subpath]

        if not commit2 == board_filename:
            gitArtifact2 = ["git", "show", artifact2 + ":" + board_subpath]

        if not commit1 == board_filename:
            stdout, stderr = settings.run_cmd(repo_path, gitArtifact1)
            with open(os.path.join(outputDir1, board_filename), "w") as fout1:
                fout1.write(stdout)
        else:
            shutil.copyfile(kicad_pcb_path, os.path.join(outputDir1, board_filename))

        if not commit2 == board_filename:
            stdout, stderr = settings.run_cmd(repo_path, gitArtifact2)
            with open(os.path.join(outputDir2, board_filename), "w") as fout2:
                fout2.write(stdout)
        else:
            shutil.copyfile(kicad_pcb_path, os.path.join(outputDir2, board_filename))

        if not commit1 == board_filename:
            gitDateTime1 = ["git", "show", "-s", '--format="%ci"', artifact1]

        if not commit2 == board_filename:
            gitDateTime2 = ["git", "show", "-s", '--format="%ci"', artifact2]

        if not commit1 == board_filename:
            stdout, stderr = settings.run_cmd(repo_path, gitDateTime1)
            dateTime1 = stdout
            date1, time1, UTC = dateTime1.split(" ")
            time1 = date1 + " " + time1
        else:
            artifact1 = board_filename
            modTimesinceEpoc = os.path.getmtime(kicad_pcb_path)
            time1 = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(modTimesinceEpoc))

        if not commit2 == board_filename:
            stdout, stderr = settings.run_cmd(repo_path, gitDateTime2)
            dateTime2 = stdout
            date2, time2, UTC = dateTime2.split(" ")
            time2 = date2 + " " + time2
        else:
            artifact2 = board_filename
            modTimesinceEpoc = os.path.getmtime(kicad_pcb_path)
            time2 = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(modTimesinceEpoc))

        return artifact1, artifact2, time1 + " " + time2

    @staticmethod
    def _get_sch_files(repo_path, kicad_project_dir, revision=None):
        """Returns the paths of all .kicad_sch files under the project
        directory, relative to the project directory, for a commit. With no
        revision, the working copy is scanned."""

        if revision is None:
            local_root = os.path.join(repo_path, kicad_project_dir)
            files = []
            for dirpath, _dirnames, filenames in os.walk(local_root):
                for filename in filenames:
                    if filename.endswith(".kicad_sch"):
                        relative = os.path.relpath(os.path.join(dirpath, filename), local_root)
                        files.append(relative.replace(os.sep, "/"))
            return sorted(files)

        cmd = ["git", "ls-tree", "-r", "--name-only", revision]
        stdout, stderr = settings.run_cmd(repo_path, cmd)

        prefix = "" if kicad_project_dir == "." else kicad_project_dir + "/"

        return sorted(
            line[len(prefix):]
            for line in stdout.splitlines()
            if line.endswith(".kicad_sch") and line.startswith(prefix)
        )

    @staticmethod
    def _write_pages(repo_path, kicad_project_dir, prj_path, output_dir, revision, is_local, page_filename):
        """Writes all .kicad_sch files for one revision into output_dir."""

        if is_local:
            sch_files = scm._get_sch_files(repo_path, kicad_project_dir)
        else:
            sch_files = scm._get_sch_files(repo_path, kicad_project_dir, revision)

        # Always include the top-level sheet, even if it is not in the revision.
        if page_filename not in sch_files:
            sch_files.append(page_filename)

        for filename in sch_files:
            output_path = os.path.join(output_dir, filename)
            output_subdir = os.path.dirname(output_path)
            if output_subdir and not os.path.exists(output_subdir):
                os.makedirs(output_subdir)

            if is_local:
                input_path = os.path.join(repo_path, kicad_project_dir, filename)
                if not os.path.exists(input_path):
                    continue
                shutil.copyfile(input_path, output_path)
            else:
                cmd = ["git", "show", revision + ":" + os.path.join(prj_path, filename)]
                stdout, stderr = settings.run_cmd(repo_path, cmd)
                if not stdout:
                    continue
                with open(output_path, "w") as fout:
                    fout.write(stdout)

    @staticmethod
    def get_pages(kicad_sch_path, repo_path, kicad_project_dir, page_filename, commit1, commit2):
        """Given two git artifacts, write out all kicad_sch files for each
        revision to its respective directory (named after the artifact)."""

        if commit1 == "local":
            commit1 = page_filename

        if commit2 == "local":
            commit2 = page_filename

        if not commit1 == page_filename:
            artifact1 = commit1.split(" ")[0]
        else:
            artifact1 = "local"
            commit1 = page_filename

        if not commit2 == page_filename:
            artifact2 = commit2.split(" ")[0]
        else:
            artifact2 = "local"
            commit2 = page_filename

        # Using this to fix the path when there is no subproject
        prj_path = kicad_project_dir + "/"
        if kicad_project_dir == ".":
            prj_path = ""

        if (not commit1 == page_filename) and (not commit2 == page_filename):
            cmd = ["git", "diff", "--name-only", artifact1, artifact2, "."]

            stdout, stderr = settings.run_cmd(repo_path, cmd)
            changed = any(line.endswith(".kicad_sch") for line in stdout.splitlines())

            if not changed:
                # just show a message, but then carry on so the files still get written
                print("\nThere is no difference in .kicad_sch file in selected commits")

        outputDir1 = os.path.join(
            settings.output_dir, artifact1
        )
        if not os.path.exists(outputDir1):
            os.makedirs(outputDir1)

        outputDir2 = os.path.join(
            settings.output_dir, artifact2
        )
        if not os.path.exists(outputDir2):
            os.makedirs(outputDir2)

        scm._write_pages(repo_path, kicad_project_dir, prj_path, outputDir1, artifact1, commit1 == page_filename, page_filename)
        scm._write_pages(repo_path, kicad_project_dir, prj_path, outputDir2, artifact2, commit2 == page_filename, page_filename)

    @staticmethod
    def get_artefacts(repo_path, kicad_project_dir, board_file):
        """Returns list of artifacts from a directory"""

        cmd = ["git", "log", "--date=format-local:%Y-%m-%d %H:%M:%S", "--pretty=format:%h | %ad | %an | %s", os.path.join(kicad_project_dir, board_file)]
        stdout, _ = settings.run_cmd(repo_path, cmd)
        artifacts = ["local"] + stdout.splitlines()

        return artifacts

    @staticmethod
    def split_repo_path(kicad_project_path):
        """Returns the root folder of the repository"""

        cmd = ["git", "rev-parse", "--show-toplevel"]

        stdout, _ = settings.run_cmd(kicad_project_path, cmd)
        repo_path = stdout.strip()

        kicad_project_dir = os.path.relpath(kicad_project_path, repo_path)

        return repo_path, kicad_project_dir
