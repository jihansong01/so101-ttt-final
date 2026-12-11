# Performance plots for this self-play run:  ../../../.venv/bin/python make_plots.py   (writes plots/*.png)
import csv, os, numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
M=[r for r in csv.DictReader(open('moves.csv'))]; G=[r for r in csv.DictReader(open('games.csv'))]
col={'X':'#d62728','O':'#1f77b4'}; os.makedirs('plots',exist_ok=True)
def arr(R,k): return np.array([float(r[k]) for r in R if r[k]!=''])
plt.rcParams.update({'font.size':11,'axes.grid':True,'grid.alpha':0.3})
# 1 placement error scatter
fig,ax=plt.subplots(figsize=(6.2,6))
for p in 'XO':
    R=[r for r in M if r['piece']==p]; x,y=arr(R,'error_x_mm'),arr(R,'error_y_mm')
    ax.scatter(x,y,s=28,alpha=0.75,c=col[p],label=f'{p} (n={len(x)})'); ax.scatter([x.mean()],[y.mean()],marker='+',s=250,c=col[p],linewidths=3)
for rad in (10,20,30): ax.add_patch(plt.Circle((0,0),rad,fill=False,ls='--',color='gray')); ax.text(rad*0.71,rad*0.71,f'{rad} mm',color='gray',fontsize=9)
ax.axhline(0,c='k',lw=0.8); ax.axvline(0,c='k',lw=0.8); ax.set_aspect('equal'); ax.set_xlim(-45,45); ax.set_ylim(-45,45)
ax.set_xlabel('Placement error along table x (mm)'); ax.set_ylabel('Placement error along table y (mm)')
ax.set_title('Placed piece centre relative to cell centre\n(+ = mean offset per piece type), 90 placements'); ax.legend(loc='upper left'); fig.tight_layout(); fig.savefig('plots/fig1_placement_error_scatter.png',dpi=150)
# 2 CDF
fig,ax=plt.subplots(figsize=(6.5,4.5))
for p,lab in (('X','X'),('O','O'),(None,'All')):
    e=np.sort(arr([r for r in M if p is None or r['piece']==p],'placement_error_mm'))
    ax.step(e,np.arange(1,len(e)+1)/len(e)*100,where='post',lw=2,c=col.get(p,'k'),label=f'{lab} (median {np.median(e):.1f} mm)')
ax.set_xlabel('Placement error  e = ||p̂ − c||  (mm)'); ax.set_ylabel('Placements with error ≤ e (%)'); ax.set_title('Cumulative distribution of placement error'); ax.legend(); ax.set_xlim(0,45); fig.tight_layout(); fig.savefig('plots/fig2_placement_error_cdf.png',dpi=150)
# 3 per game
g=np.array([int(r['game']) for r in G]); tries=np.array([int(r['grasp_tries']) for r in G]); held=np.array([int(r['grasp_held']) for r in G])
ft=np.array([np.mean([int(m['grasp_tries'])==1 for m in M if m['game']==r['game']])*100 for r in G]); adj=np.array([int(r['player_adjust'])+int(r['player_fix_by_hand']) for r in G])
fig,ax=plt.subplots(figsize=(8,4.5)); w=0.27
ax.bar(g-w,tries,w,label='Grasp attempts',color='#999'); ax.bar(g,held,w,label='Successful grasps',color='#2ca02c'); ax.bar(g+w,adj,w,label='Player interventions',color='#ff7f0e')
ax.set_xlabel('Game number'); ax.set_ylabel('Count per game'); ax.set_xticks(g)
ax2=ax.twinx(); ax2.plot(g,ft,'k-o',label='First-try pickup rate'); ax2.set_ylabel('First-try pickup rate (%)'); ax2.set_ylim(0,105); ax2.grid(False)
h1,l1=ax.get_legend_handles_labels(); h2,l2=ax2.get_legend_handles_labels(); ax.legend(h1+h2,l1+l2,loc='upper right',fontsize=9)
ax.set_title('Per-game grasping performance (10 self-play games, 9 moves each)'); fig.tight_layout(); fig.savefig('plots/fig3_per_game.png',dpi=150)
# 4 error by cell
fig,ax=plt.subplots(figsize=(7.5,4.5))
data=[arr([r for r in M if int(r['cell'])==c],'placement_error_mm') for c in range(1,10)]
ax.boxplot(data,tick_labels=[str(c) for c in range(1,10)]); ax.set_xlabel('Board cell (top-camera numbering: 1 = top-left, 9 = bottom-right)'); ax.set_ylabel('Placement error (mm)')
ax.set_title('Placement error by target cell (10 placements per cell)'); fig.tight_layout(); fig.savefig('plots/fig4_error_by_cell.png',dpi=150)
# 5 tries per move
fig,ax=plt.subplots(figsize=(6.5,4.5)); bins=np.arange(0.5,9.5,1)
for p,off in (('X',-0.18),('O',0.18)):
    t=arr([r for r in M if r['piece']==p],'grasp_tries'); h,_=np.histogram(t,bins); ax.bar(np.arange(1,9)+off,h,0.36,color=col[p],label=f'{p} (mean {t.mean():.2f})')
ax.set_xlabel('Grasp attempts needed to pick up the piece'); ax.set_ylabel('Number of moves'); ax.set_xticks(range(1,9)); ax.set_title('Grasp attempts per move'); ax.legend(); fig.tight_layout(); fig.savefig('plots/fig5_grasp_attempts.png',dpi=150)
# 6 time per move
fig,ax=plt.subplots(figsize=(5.5,4.5))
ax.boxplot([arr([r for r in M if r['piece']==p],'seconds') for p in 'XO'],tick_labels=['X moves','O moves']); ax.set_ylabel('Time per move, pickup to verified placement (s)'); ax.set_xlabel('Piece type'); ax.set_title('Move duration'); fig.tight_layout(); fig.savefig('plots/fig6_time_per_move.png',dpi=150)
# 7 outcome of every grasp attempt
fig,ax=plt.subplots(figsize=(6.5,4.5))
for i,p in enumerate('XO'):
    R=[r for r in M if r['piece']==p]; hd=len(R); tr=int(arr(R,'grasp_tries').sum())
    ax.bar(i,hd,color='#2ca02c',label='Held' if i==0 else None); ax.bar(i,tr-hd,bottom=hd,color='#d62728',label='Missed' if i==0 else None)
    ax.text(i,tr+2,f'{hd/tr*100:.0f}% success\n({hd}/{tr})',ha='center')
ax.set_xticks([0,1]); ax.set_xticklabels(['X','O']); ax.set_xlabel('Piece type'); ax.set_ylabel('Number of grasp attempts'); ax.set_ylim(0,180); ax.set_title('Outcome of every grasp attempt'); ax.legend(); fig.tight_layout(); fig.savefig('plots/fig7_grasp_outcomes.png',dpi=150)
print('saved:',sorted(os.listdir('plots')))
