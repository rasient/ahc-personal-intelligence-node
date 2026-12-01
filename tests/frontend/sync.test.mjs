import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const source=fs.readFileSync(new URL('../../src/ahc_node/ui/js/views/devices.js',import.meta.url),'utf8');
test('preview invalidation is checked before display and before send',()=>{
 assert.match(source,/if\(rev!==revision\|\|!main\.isConnected\)return;mount\(preview/);
 assert.match(source,/if\(rev!==revision\|\|!main\.isConnected\)throw Error\('stale preview'\);const packet/);
});
