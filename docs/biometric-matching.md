# UC-1 biometric matching: why sign-in compares embeddings instead of training a classifier

Requirement 4 of the professor's `proj_spec.docx` suggests a YOLO-based procedure to train and classify faces, or a short audio classifier. Reports 1 and 2 (§2.2 and §4.2) leave the model choice open. This implementation uses pretrained networks and compares embeddings:

| Kind | Model | Match rule |
|---|---|---|
| Face | dlib ResNet through `face_recognition`, 128 numbers | Closest enrolled face with Euclidean distance below 0.47 |
| Voice | GE2E speaker encoder through `resemblyzer`, 256 numbers | Closest enrolled voice with cosine similarity above 0.78 |

The training happened before the networks were released. Each was trained on many labeled people to place samples of the same person close together and different people far apart. dlib's face network, for example, saw about three million faces. Enrolling an account computes the embedding of its one sample and saves it in `data/biometrics/<account_id>.<kind>.json`. Sign-in classifies the live sample as the closest enrolled account, or as nobody when no account is close enough. This open-set nearest-neighbour classifier needs no retraining step when an account is added.

## Experiment

We tested whether a classifier trained on the stored embeddings would sign people in more reliably. We used Labeled Faces in the Wild (LFW), the standard public face benchmark, which `scikit-learn` can download. Each photo went through the app's own pipeline (`_face_media` and `_face_vector`), so photos the app would reject were left out.

- **Accounts:** 288 people, each enrolled with one photo as the app does.
- **Sign-in photos:** 541 other photos of those people, often taken years apart.
- **Strangers:** 301 people who never registered.
- **Classifiers:** linear SVM, logistic regression and RBF SVM, trained on the enrolled embeddings. Each classifier's acceptance bar was set to let in the same share of strangers as the 0.47 rule. This gives the classifiers their best case at equal security.

| Method (1 sample per account) | Right person | Wrong person | Stranger let in | Training time |
|---|---|---|---|---|
| **Nearest embedding (the app)** | **71.3%** | 0.2% | 1.7% | none |
| Linear SVM | 52.5% | 0.0% | 1.7% | 145 ms |
| RBF SVM | 45.5% | 0.2% | 1.7% | 36 ms |
| Logistic regression | 23.1% | 0.0% | 1.7% | 38 ms |

We also tried 58 people with three enrolled photos each. Nearest embedding still won: 88.7% right person against 81.1% for the best classifier, the RBF SVM, with 0.7% of strangers let in by both. A second sample helps more than a classifier does, but decision 3 deliberately keeps one sample per account.

The same data checks the 0.47 threshold. A looser bar signs in more of the right people and lets in many more strangers:

| Max distance | Right person | Wrong person | Stranger let in |
|---|---|---|---|
| 0.45 | 63.2% | 0.2% | 1.3% |
| **0.47** | **71.3%** | 0.2% | 1.7% |
| 0.50 | 81.1% | 0.9% | 4.0% |
| 0.55 | 92.6% | 2.4% | 20.6% |
| 0.60 (library default) | 95.0% | 3.9% | 64.8% |

LFW is harder than a live demo, because its photos come from different years, lighting and cameras. A face captured in the app moments after enrollment scored a distance of 0.32 in our end-to-end check, well inside the bar. A different person scored 0.83.

## Decision

Sign-in keeps nearest-embedding matching. A trained classifier was not added, for these reasons:

1. **It was less accurate.** With one sample per account, each person is a class with one example. A classifier only learns from that single point and generalizes worse than the distance itself.
2. **It still needs a threshold.** A classifier always picks one of the accounts it knows. Keeping out strangers takes a score bar, which is the same job the distance threshold already does.
3. **It must be retrained.** Every registration and staff account would need retraining, adding the chance of a stale or half-written model file next to `data/store.json`.
4. **It slows sign-in.** Importing `scikit-learn` took about 3 seconds on our test Mac, and the first sign-in would pay that cost. `scikit-learn` is already installed as a dependency of `librosa`, so the problem is cost, not a new package.
5. **YOLO does not fit cleanly.** YOLO detects faces but does not identify them, so it would still need an identity stage. The usual package, `ultralytics`, is AGPL-3.0 licensed and downloads model weights at runtime.

Voice sign-in was not measured in this experiment. It stores one clip per account and matches it the same way, so reasons 1 to 4 apply to it as well.

## Reproducing

The test code and LFW photos are not kept in the repository. To repeat the test:

1. Download LFW with `sklearn.datasets.fetch_lfw_people`.
2. Embed the photos through `app.biometrics._face_media` and `_face_vector`.
3. Enroll the first photo of each person who has several, and use the rest as sign-in photos.
4. Use people with only one photo as strangers.
5. Compare nearest-distance matching with `sklearn.svm.LinearSVC`, `SVC` and `LogisticRegression` at the same stranger rate.

The sample was drawn with seed 322.
