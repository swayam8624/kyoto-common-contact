#!/usr/bin/env node
// Render repeatable presentation takes of the archived trajectories.
const { mkdtempSync, mkdirSync, rmSync, existsSync } = require('node:fs');
const { spawnSync } = require('node:child_process');
const { join, resolve } = require('node:path');
const { tmpdir } = require('node:os');
const { pathToFileURL } = require('node:url');

const [atlasPath, outputPath, playwrightPath] = process.argv.slice(2);
if (!atlasPath || !outputPath || !playwrightPath) {
  throw new Error('Usage: capture_rbc_visual_atlas.cjs ATLAS.html NEW_OUTPUT PLAYWRIGHT_MODULE');
}
const { chromium } = require(resolve(playwrightPath));
const takes = [
  { name: '01-contour-study', mode: 'contour', frames: 80, hero: 30, orbit: .73, zoom: .94 },
  { name: '02-particle-motion', mode: 'particles', frames: 80, hero: 38, orbit: .48, zoom: .94 },
  { name: '03-geometry-comparison', mode: 'audit', frames: 80, hero: 46, orbit: .43, zoom: 1.00 },
  { name: '04-v4-versus-flat', mode: 'timing', frames: 48, hero: 26, orbit: .25, zoom: 1.00 },
  { name: '05-workload-map', mode: 'terrain', frames: 180, hero: 12, orbit: .50, zoom: .96 },
];

function encode(directory, destination) {
  const result = spawnSync('ffmpeg', ['-v', 'error', '-n', '-framerate', '18',
    '-i', join(directory, '%03d.jpg'), '-vf', 'tpad=start_duration=0.5:stop_duration=0.75:start_mode=clone:stop_mode=clone,fps=24',
    '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
    '-pix_fmt', 'yuv420p', '-movflags', '+faststart', destination], { stdio: 'inherit' });
  if (result.error || result.status !== 0) throw result.error ?? new Error('FFmpeg failed');
}

async function main() {
  const output = resolve(outputPath);
  mkdirSync(output, { recursive: true });
  for (const { name } of takes) {
    if (['png', 'mp4'].some(extension => existsSync(join(output, `${name}.${extension}`)))) {
      throw new Error(`Capture would overwrite ${name}`);
    }
  }
  const browser = await chromium.launch({channel:'chrome', args:['--enable-webgl','--enable-unsafe-swiftshader']});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:810}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    await page.goto(pathToFileURL(resolve(atlasPath)).href);
    await page.waitForFunction(() => Boolean(window.atlas));
    const shot = (take, index) => page.evaluate(({take,index}) => {
      window.atlas.shot({mode:take.mode,frame:index,azimuth:-1.17+take.orbit*index/(take.frames-1),distance:take.zoom});
    }, {take,index});
    for (const take of takes) {
      await shot(take, take.hero);
      if (errors.length) throw new Error(errors.join('\n'));
      await page.screenshot({path:join(output,`${take.name}.png`)});
      const scratch = mkdtempSync(join(tmpdir(),'kyoto-capture-'));
      try {
        for (let i=0;i<take.frames;i++) {
          await shot(take,i);
          await page.screenshot({path:join(scratch,`${String(i).padStart(3,'0')}.jpg`),quality:94});
        }
        if (errors.length) throw new Error(errors.join('\n'));
        encode(scratch,join(output,`${take.name}.mp4`));
      } finally {
        rmSync(scratch,{recursive:true,force:true});
      }
      console.log(`${take.name}: ${take.frames} recorded states`);
    }
  } finally {
    await browser.close();
  }
}

main().catch(error=>{ console.error(error);process.exitCode=1; });
