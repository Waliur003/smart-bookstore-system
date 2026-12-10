# Defending the face login implementation (CSC 322)

**What the project originally proposed:** The SRS listed a possible YOLO-based face classifier, but it left the exact recognition model to the design stage.

**What the current demo actually uses:** `face_recognition` (dlib ResNet) detects a face and creates a **128-dimensional face embedding**. The system saves the enrollment embedding, then compares an incoming sample using Euclidean distance. If it is not close enough to any enrolled user, access is denied. Voice login uses a similar embedding-comparison design with Resemblyzer.

**Why not YOLO?** YOLO is primarily an object detector. It can *locate* faces, but detection alone does **not** identify which registered person a face belongs to. Identification still needs an embedding model or trained identity classifier. With just one enrollment photo per user, the pretrained embedding approach avoids training a new model for every signup and is simpler to integrate locally.

**What this does not prove:** The demo does not establish that embedding matching is always more accurate or secure than every YOLO-assisted solution. YOLO could be used to detect faces before embedding. Your team has a more detailed analysis and benchmark claims in `docs/biometric-matching.md`; use its stated methods and limitations rather than claiming it is a universal result.

**Sample explanation for a presentation:**

> The course specification suggested YOLO, but our final design uses a pretrained face embedding model. YOLO can detect a face, but face detection and recognizing a specific customer are different tasks. Our system creates an embedding for each enrolled face and compares a new sample with existing embeddings. We chose this because it supports adding customers without retraining a classifier and runs locally. We documented the choice, and we know a production login would need anti-spoofing, multiple enrollment samples, and stronger validation.

**Security limitation:** A single-image biometric login without liveness/anti-spoofing checks is appropriate only as a classroom prototype. Don't use it for real customer or financial accounts. If your instructor requires YOLO specifically, confirm whether the current alternative satisfies the grading rubric.
