from slurm.generator import render_cp2k_slurm


def test_srun_uses_n_and_gres(monkeypatch):
    monkeypatch.setenv("CP2KFLOW_CP2K_BIN", "/opt/cp2k/bin/cp2k.psmp")
    monkeypatch.setenv("CP2KFLOW_CP2K_DATA", "/opt/cp2k/data")
    monkeypatch.setenv("CP2KFLOW_CP2K_SETUP", "")
    monkeypatch.setenv("CP2KFLOW_MPI_LAUNCHER", "srun")
    monkeypatch.setenv("CP2KFLOW_GRES", "2")
    monkeypatch.setenv("CP2KFLOW_ENV_FILE", "/nonexistent/env_gpu.sh")
    text = render_cp2k_slurm()
    assert "srun -n $SLURM_NTASKS" in text
    assert "#SBATCH --gres=gpu:2" in text
    assert 'export CP2K_DATA_DIR="/opt/cp2k/data"' in text


def test_mpirun_uses_np(monkeypatch):
    monkeypatch.setenv("CP2KFLOW_CP2K_BIN", "/opt/cp2k/bin/cp2k.psmp")
    monkeypatch.setenv("CP2KFLOW_CP2K_DATA", "/opt/cp2k/data")
    monkeypatch.setenv("CP2KFLOW_CP2K_SETUP", "")
    monkeypatch.setenv("CP2KFLOW_MPI_LAUNCHER", "/usr/bin/mpirun")
    monkeypatch.setenv("CP2KFLOW_ENV_FILE", "/nonexistent/env.sh")
    text = render_cp2k_slurm()
    assert "/usr/bin/mpirun -np $SLURM_NTASKS" in text
