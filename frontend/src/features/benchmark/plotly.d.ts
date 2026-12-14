declare module 'plotly.js-basic-dist-min' {
  const plotly: Pick<typeof import('plotly.js'), 'react' | 'purge'>
  export default plotly
}
