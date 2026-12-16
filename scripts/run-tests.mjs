import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import process from 'node:process';

const rootDir = process.cwd();
const args = process.argv.slice(2);
const backendOnly = args.includes('--backend');
const frontendOnly = args.includes('--frontend');

const isWin = process.platform === 'win32';
const backendDir = path.join(rootDir, 'backend');
const pylibsDir = path.join(backendDir, '.pylibs');
const windowsVenvPython = path.join(backendDir, '.venv', 'Scripts', 'python.exe');
const unixVenvPython = path.join(backendDir, '.venv', 'bin', 'python');
const venvPython = isWin ? windowsVenvPython : unixVenvPython;
const pythonBin = existsSync(venvPython)
  ? venvPython
  : (isWin ? 'python' : 'python3');
const existingPythonPath = process.env.PYTHONPATH ? `${path.delimiter}${process.env.PYTHONPATH}` : '';
const pythonPath = existsSync(pylibsDir)
  ? `${backendDir}${path.delimiter}${pylibsDir}${existingPythonPath}`
  : `${backendDir}${existingPythonPath}`;

let status = 0;

if (!frontendOnly) {
  console.log('[NEUAURA] Running backend pytest suite...');
  const res = spawnSync(pythonBin, ['-m', 'pytest', '-v'], {
    cwd: backendDir,
    stdio: 'inherit',
    env: { ...process.env, PYTHONPATH: pythonPath },
  });
  if (res.status !== 0) status = res.status ?? 1;
}

if (!backendOnly) {
  console.log('[NEUAURA] Running frontend tests...');
  const npmCmd = isWin ? 'npm.cmd' : 'npm';
  const res = spawnSync(npmCmd, ['test'], {
    cwd: path.join(rootDir, 'frontend'),
    stdio: 'inherit',
    shell: isWin,
  });
  if (res.status !== 0) status = res.status ?? 1;
}

process.exit(status);
