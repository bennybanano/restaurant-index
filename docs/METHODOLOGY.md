# How the score is made

## The problem

A place's rating means different things on different platforms. In Trondheim (December 2026,
places with 10+ reviews):

| Platform | Places | Typical rating | Middle 80% | Share of 5-star reviews |
|---|---|---|---|---|
| Google | 304 | 4.40 | 3.9 – 4.8 | 58% |
| Tripadvisor | 137 | 4.10 | 3.4 – 4.7 | 50% |
| foodora | 168 | 4.20 | 3.8 – 4.5 | (no histogram) |

Averaging raw stars rewards places that happen to be listed on generous platforms, and a
simple review-count weighting lets one huge platform drown out the others. Review counts also
mislead: 2,000 Google reviews do not make a rating twenty times more trustworthy than 100,
because every platform has its own lean (Google reviewers are locals, Tripadvisor's are
tourists, Wolt and foodora rate the delivered meal).

## The model

Every place has one hidden quality, θ (average 0, spread 1 across the city). Each platform
sees it through its own lens:

```
rating on platform p  =  a_p  +  b_p · θ  +  platform lean  +  review noise
                         typical   how far a          δ_p²         s_p² / n
                         rating    better place
                                   moves the rating
```

- **a_p, b_p** are learned from places rated on several platforms (EM / empirical Bayes).
  Trondheim: Google a = 4.36, b = 0.37; Tripadvisor a = 4.04, b = 0.57; foodora a = 4.22, b = 0.18.
  So one step up in quality moves Tripadvisor 0.57 stars but foodora only 0.18.
- **Review noise** shrinks with the number of reviews n. Its size s_p² comes from each place's
  own star histogram where the platform gives one (Google, Tripadvisor), pulled towards the
  platform-wide value, plus the rounding of displayed averages.
- **Platform lean δ_p** does not shrink with more reviews. It is what caps a platform's weight:
  past about s²/δ² reviews (Google ≈ 80, Tripadvisor ≈ 40, foodora ≈ 20) extra reviews add
  little. δ is never allowed below 0.3·b, so no single platform can claim to explain more than
  ~92% of quality.

The score is the posterior mean of θ, mapped to `60 + 15·θ` (60 = a typical place, 75 = one
standard deviation better). The ± shown is the 80% range. A place with few reviews is pulled
towards 60 rather than ranked on a lucky handful of 5-star reviews.

## Checks against unreliable ratings

- **Too perfect.** A listing with far fewer 1–3 star reviews than even the best-rated places
  in the city get (binomial test against the 25th percentile of low-star share among places
  rated 4.5+, p < 0.02) keeps only 40% of its weight. Often a sign of reviews solicited from
  happy guests.
- **Disagreeing platform.** If one platform's rating sits far from what the others imply
  (leave-one-out residual beyond 2.5 standard errors), it is down-weighted (Huber weight).
- **Copied ratings.** foodora shows Google's rating for some restaurants (same score, same
  review count: 8 of 86 matched places in Trondheim). Those are counted once, as Google.
- **Delivery apps lean together.** Wolt and foodora both rate the delivered meal, so they agree
  with each other far more than with Google (Trondheim: r = 0.64 between them, 0.36 for Google
  and Wolt). Their leans are modelled as correlated (estimated from places also rated on
  Google or Tripadvisor; capped at 0.9) and combined by generalised least squares, so two
  delivery ratings count as somewhat more than one, not as two independent witnesses. Without
  this, places rated only on Wolt and foodora took the top spots.
- **Duplicates.** Two listings of the same place on one platform (≤150 m, same name) are merged.

All of these are shown as flags on the place; nothing is hidden.

## Lenses

| Lens | How |
|---|---|
| Best overall | all platforms, ranked by score minus a confidence margin (k · sd; default k = 0.5) |
| Best food | delivery apps and Tripadvisor's food sub-score count more, service less |
| Best value | score adjusted for the price level (residual after a price regression) |
| Hidden gems | at most max(60, 40th percentile) reviews and score ≥ 68 |
| Most consistent | penalises a wide spread of stars |
| Most reliable | two or more platforms and a strict margin (k = 1.64) |
| Most improved | the star mix of reviews added since the previous monthly snapshot (Google and Tripadvisor histograms differenced) |

## Matching listings across platforms

Name similarity (accent-folded, generic words such as "restaurant" and "AS" removed) and
distance must both pass: ≥ 62 within 60 m, ≥ 75 within 200 m, ≥ 87 within 600 m, ≥ 95 within
4 km for Tripadvisor (its coordinates are loose). Pairs are taken best-first, one-to-one, and a
full-name match always beats one that only shares a word ("Bakklandet").

## Limits

- θ is "what reviewers on these platforms think", not an inspector's verdict.
- Delivery ratings describe the delivered meal; places rated only there are flagged.
- With one snapshot, recency cannot be weighed yet; it needs two monthly refreshes.
