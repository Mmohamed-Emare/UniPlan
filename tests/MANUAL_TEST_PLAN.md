# UniPlan – Phase 4 Manual Testing

Course: CSAI 203 – Introduction to Software Engineering
Project: UniPlan
Phase: 4 – Core Functionality Prototype

## 1. Testing Objective

This document records the main manual test scenarios
used to verify the implemented Phase 4 prototype.

Testing is performed using simulated academic data
and authorized demonstration accounts.

## 2. Core Functional Test Summary

| Test ID | Requirement | Test Scenario | Current Result |
|---|---|---|---|
| TC-01 | FR-02 | Login and role-based dashboard access | Core flow tested |
| TC-02 | FR-04 | Browse and manage mock course catalogue | Implemented and tested |
| TC-03 | FR-05 | Add and remove courses from My Plan | Tested |
| TC-04 | FR-06 | Validate prerequisites and section capacity | Logic implemented; negative cases need evidence |
| TC-05 | FR-07 | Generate timetable alternatives | Tested |
| TC-06 | FR-08 | Compare and select a timetable | Tested |
| TC-07 | FR-10 | TA creates an assignment brief | Tested |
| TC-08 | FR-11 | Student views assignment information | Tested |
| TC-09 | FR-12 | Student submits a file and receives a receipt | Tested end-to-end |
| TC-10 | FR-13 | Create personal tasks and update their status | Tested |
| TC-11 | FR-21 | Enter grades and calculate semester/cumulative GPA | Tested |

## 3. Detailed Test Scenarios

### TC-01 – Authentication and Role Access
- Open the application.
- Sign in using a demonstration account.
- Verify role-appropriate dashboard redirection.
- Verify access restrictions for protected routes.

### TC-02 – Course Catalogue
- Open the Course Catalogue.
- Browse available mock courses.
- Review course information and available sections.
- Verify catalogue management using an authorized account.

### TC-03 – Personal Course Selection
- Open a course.
- Add an available section to My Plan.
- Verify that the selected course appears in the plan.
- Remove the section and verify the updated plan.

### TC-04 – Prerequisite and Capacity Validation
- Review prerequisite records.
- Verify that unmet prerequisites are identified.
- Review section capacity and availability.
- Record the actual results of each negative test separately.

### TC-05 – Timetable Generation
- Open Schedule Lab.
- Request automatic timetable generation.
- Review the generated alternatives.

### TC-06 – Timetable Comparison and Selection
- Compare available timetable alternatives.
- Review schedule metrics.
- Select an alternative.
- Verify that the selected timetable appears in the student timetable.

### TC-07 – Assignment Brief Management
- Sign in using an authorized TA account.
- Create an assignment for an assigned course.
- Verify the assignment details.

### TC-08 – Student Assignment Information
- Sign in using a student account.
- Open an available assignment.
- Review its instructions and deadline.

### TC-09 – Final Assignment Submission
- Select an allowed file.
- Submit the assignment.
- Verify the submission receipt and version information.
- Verify that authorized staff can review and download the submitted file.

### TC-10 – Personal Academic Tasks
- Create a personal task.
- Add a due date.
- Change its status to In Progress.
- Change its status to Completed.
- Verify that the updated task appears in the dashboard.

### TC-11 – GPA Calculator
- Enter a numeric grade.
- Enter a letter grade.
- Verify grade-point conversion.
- Verify Semester GPA.
- Verify Cumulative GPA.
- Verify that saved entries can be updated and removed.

## 4. Testing Limitations

- Testing uses simulated academic records.
- GPA conversion values are demonstration values, not an official university policy.
- AI Study Lab functionality is not included in the demonstrated core test set.
- Performance under 20 concurrent users has not been established by this manual testing.
- Additional negative and boundary tests may be required before final delivery.

## 5. Evidence

Screenshots and supporting evidence should be added
after the corresponding test has been executed and verified.

No test result should be reported as passed without
actual execution evidence.

## 6. Automated Regression Test Checkpoint

An automated regression suite was executed locally as part of Phase 4 verification. Its test source files are not included in this repository; the result below records the local execution.

The complete automated test suite was executed on December 11, 2026.

Execution command:
`python -m unittest discover -s tests -q`

Recorded result:
- Total tests executed: 440.
- Passed: 440.
- Failures: 0.
- Errors: 0.
- Execution time: 7.861 seconds.

The automated suite covers authentication, profile management, course selection, timetable operations, assignments, personal tasks, GPA operations, and administrator workflows.

This automated test result is separate from manual testing. It does not establish that every manual scenario in this document has been executed. Manual test results must be recorded separately and supported by actual execution evidence.
