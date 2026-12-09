// Astro configuration: a fully static site served by GitHub Pages under the repository path.
// Global context: every page is prerendered from JSON written by `llmbench build` (src/llmbench/export_site.py).
// Docs: https://docs.astro.build/en/reference/configuration-reference/ (site, base, output, trailingSlash).
import { defineConfig } from 'astro/config';

export default defineConfig({
  site: 'https://burnycoder.github.io', // Canonical origin of the GitHub Pages deployment.
  base: '/countless-llm-benchmarks-on-one-place', // Project pages live under /<repo>/; links use import.meta.env.BASE_URL.
  output: 'static',
  trailingSlash: 'ignore',
});
