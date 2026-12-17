# M5 Rohima Ahmed - Developer

**Requirements:** FR17-FR20  
**Services:** SS9 Analytics, SS10 Similarity Engine

## Files I own

- `backend/app/services/similarity.py`
- `backend/app/routers/insight.py (heatmap, grades CSV, similarity)`
- `frontend/src/pages/Staff.jsx (SimilarityPage, PairView, Heatmap)`

## Diagram -> code

- Level 2 component diagram: each "... manager" is a class with the same name in the files above.
- Level 3 class diagram: interfaces are abstract classes (ABC); managers hold them as attributes, never concrete classes.
- Sequence diagram: Review similarity reports (SD 5): list pairs above the threshold, open one side by side, flag it; escalation without a note is refused.

## What I show in the demo video

- Run the comparison on Count primes and open the 100% pair.
- Export the similarity report as PDF.

## My work log

<!-- Rohima Ahmed: add a line here for each change you push to this branch. -->
