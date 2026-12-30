"""Refresh the attribution list without replacing the product tour."""
from html import escape
import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'public'
links={'CC BY 2.0':'licenses/by/2.0/','CC BY 4.0':'licenses/by/4.0/','CC0':'publicdomain/zero/1.0/'}
def row(record):
    name,author,license,page=(escape(record[k]) for k in ('name','author','license','page'))
    assert page.startswith('https://commons.wikimedia.org/wiki/')
    if license in links:
        license=f'<a href="https://creativecommons.org/{links[license]}">{license}</a>'
    return f'<li><a href="{page}">{name}</a><span>{author}</span><span>{license}</span></li>'
items=json.loads((root/'objects/credits.json').read_text(encoding='utf-8'))
rows='\n'.join(row(it) for it in items if (root/'objects'/(it['id']+'.webp')).exists())
three=(root/'work/model/three.min.js').read_text(encoding='utf-8').split('*/',1)[0]
(root/'shared/three-license.txt').write_text(three.lstrip('/*! ').strip()+'\n', encoding='utf-8')

page=root/'credits.html'
start='<!-- photo-credits:start -->'
end='<!-- photo-credits:end -->'
before, credits=page.read_text(encoding='utf-8').split(start)
_, after=credits.split(end)
page.write_text(before+start+'\n'+rows+'\n'+end+after, encoding='utf-8', newline='\n')
