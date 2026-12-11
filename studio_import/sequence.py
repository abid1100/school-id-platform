"""Flag a local similarity drop for review; never assigns a roll."""
def dips(scores,margin):
    out=[]
    for i,s in enumerate(scores):
        neighbors=[scores[j] for j in (i-1,i+1) if 0 <= j < len(scores)]
        out.append(bool(neighbors) and min(neighbors)-s >= margin)
    return out
