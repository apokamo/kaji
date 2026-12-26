# Implement by Type: feat (implementing a new feature)

The procedure for implementing an Issue of `type:feature` with `/kaji-issue-implement`.

## Nature of a feat implementation

- Implement the **interface definition** and **use cases** of the design document as the contract.
- Apply the standard TDD cycle (Red → Green → Refactor) as is.
- Mostly new code. Make the changes to existing code that the design document describes, including structural ones.
  Do not mix in refactoring unrelated to the feature.

## Procedure

### Step F1: Recheck the interface and usage examples in the design document

- From "Interface" and "Usage examples" in the design document, identify **the code the caller writes**
- Make the usage example patterns the first targets of the tests (tests written from the user's point of view have the
  highest regression value). They pass with calls exactly as in the usage examples

### Step F2: Cover the use cases with acceptance tests

Cover the use cases in the design document with acceptance tests.
