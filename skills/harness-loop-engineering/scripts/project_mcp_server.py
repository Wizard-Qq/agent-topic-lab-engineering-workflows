#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from harness_common import load_toml,project_root
def inspect(root):
 d=load_toml(root/'.harness/project.toml'); eps=list((root/'.harness/episodes').glob('*/episode.json')) if (root/'.harness/episodes').exists() else []; return {'project_root':str(root),'project':d.get('project',{}),'harness':d.get('harness',{}),'episode_count':len(eps)}
def main()->int:
 p=argparse.ArgumentParser(); p.add_argument('--project',default='.'); p.add_argument('--self-test',action='store_true'); a=p.parse_args()
 try:
  root=project_root(Path(a.project))
  if a.self_test: print(json.dumps({'schema_version':1,'ok':True,'inspection':inspect(root)},indent=2)); return 0
  from mcp.server.fastmcp import FastMCP
  mcp=FastMCP('project-harness-readonly')
  @mcp.tool()
  def inspect_project()->dict: return inspect(root)
  mcp.run(); return 0
 except Exception as e: print(json.dumps({'schema_version':1,'ok':False,'error':str(e)},indent=2)); return 2
if __name__=='__main__':sys.exit(main())
