# USE CASE SPECIFICATION

AI-Based College Complaint Management System

Detailed Use Case Document

Prepared from the supplied Software Requirements Specification (SRS)

# Document Control

| Item | Description |
| --- | --- |
| System | AI-Based College Complaint Management System |
| Document | Detailed Use Case Specification |
| Basis | User-provided SRS: project overview, stakeholder requirements, functional requirements, business rules, data requirements and interface requirements |
| Purpose | Describe actor interactions and expected system behaviour in a form suitable for analysis, design and implementation |
| Scope boundary | The platform manages complaints and communication; it does not physically resolve the reported issues. |

# 1. Introduction

This document translates the supplied SRS into detailed use cases. It describes what each actor can do, how the system responds, the conditions that must be satisfied, and the outcomes that are expected.

The system is a web-based complaint-management platform for students and college staff. It uses an AI module to classify complaints, assess seriousness, assign an initial priority, and support routing to the appropriate authority. It also supports status tracking, messaging, image attachments, Proctor–student assignment management, and escalation.

The use cases below preserve the roles, categories, status values and access restrictions stated in the SRS. Where the SRS does not define an exact rule or workflow, the document explicitly marks it as an item requiring confirmation rather than inventing a behaviour.

# 2. System Scope and Boundary

- Included: login and role identification; complaint submission by students and staff; image upload; AI complaint classification and seriousness assessment; authority routing; priority assessment and reassessment; complaint status management; complaint tracking; complaint-related messaging; Proctor–student assignment management; complaint forwarding/escalation; complaint history.

- Excluded: physical or operational resolution of the reported issue. The system records, routes, tracks and facilitates communication about complaints.

- Supported complaint categories for student submissions: Academic-related, Department-related and College-level.

- Supported complaint statuses: Pending, In Progress and Resolved.

- Supported user roles: Student, Staff, Proctor, HOD and Principal. A Proctor is a staff member with additional permissions. The system has only one Principal account.

# 3. Actors and Their Responsibilities

| Actor | Description and permitted responsibilities |
| --- | --- |
| Student | Logs in; submits academic, department-related and college-level complaints; uploads images; views own complaints and status; communicates with the concerned authority. |
| Staff | Logs in; submits complaints related to students or other relevant issues; uploads images; views own submitted complaints and status; communicates with the concerned authority. |
| Proctor | Staff member using staff credentials. Views currently assigned students; adds/removes students; views and handles academic complaints of currently assigned students; updates relevant complaint information and communicates. |
| HOD | Views department-related complaints assigned to them; communicates about complaints; views and communicates about matters forwarded/escalated to the Principal; may forward/escalate complaints to the Principal where required. |
| Principal | Single account. Views and communicates only about complaints assigned or forwarded to the Principal, including escalated complaints. Cannot view complaints assigned exclusively to Proctors or HODs. |
| AI Module | Supporting system actor/service. Receives complaint descriptions, identifies category and seriousness, returns category and initial priority, and supports periodic reassessment of unresolved complaints. |
| Backend / Database | Supporting system components. Authenticate and authorize requests, persist complaint and assignment data, retrieve records, store messages, status changes, escalation history and attachment references. |

# 4. Actor Access Summary

| Function | Student | Staff | Proctor | HOD | Principal | AI module |
| --- | --- | --- | --- | --- | --- | --- |
| Log in | Yes | Yes | Yes* | Yes | Yes | — |
| Submit complaint | Yes | Yes | As staff** | — | — | — |
| Upload complaint image | Yes | Yes | As staff** | — | — | — |
| View own submitted complaints | Yes | Yes | As staff** | — | — | — |
| View academic complaints for assigned students | — | — | Yes | — | — | — |
| View department complaints assigned to role | — | — | — | Yes | — | — |
| View complaints assigned/forwarded to Principal | — | — | — | — | Yes | — |
| Manage Proctor–student list | — | — | Yes | — | — | — |
| Classify / assess seriousness | — | — | — | — | — | Yes |
| Assign initial priority / reassess | — | — | — | — | — | Yes |
| Communicate on accessible complaints | Own | Own | Assigned | Assigned/forwarded | Assigned/forwarded | — |
| Forward / escalate | — | — | May forward where applicable*** | Yes | — | — |

* Proctors use their staff credentials. ** The SRS identifies Proctors as staff members, but does not separately describe a Proctor's own complaint-submission workflow. *** The SRS gives Proctor-to-HOD as an example of escalation and says Proctors handle academic complaints; the exact forwarding permission and workflow should be confirmed.

# 5. Use Case Model – Textual Overview

The system boundary is the AI-Based College Complaint Management System. The actors outside the boundary are Student, Staff, Proctor, HOD, Principal and the AI Module. The following use cases occur within the boundary:

- UC-01 Authenticate User

- UC-02 Submit Student Complaint

- UC-03 Submit Staff Complaint

- UC-04 Upload Complaint Image

- UC-05 Classify Complaint Using AI

- UC-06 Route Complaint to Responsible Authority

- UC-07 Assess and Reassess Complaint Priority

- UC-08 View and Track Complaint

- UC-09 Manage Complaint Status

- UC-10 Exchange Complaint Messages

- UC-11 Manage Proctor–Student Assignment

- UC-12 View and Handle Assigned Academic Complaint

- UC-13 View and Handle Department Complaint

- UC-14 View and Handle Principal-Assigned Complaint

- UC-15 Forward or Escalate Complaint

- UC-16 View Complaint History

Relationship notes: UC-02 and UC-03 may invoke UC-04 when an image is attached. Complaint submission invokes UC-05, UC-06 and UC-07 as system processing steps. UC-08, UC-09, UC-10 and UC-16 are subject to role-based authorization. UC-15 changes the authority assignment and creates an escalation record. These are logical relationships for the use case model; implementation may combine them into one workflow.

# 6. Detailed Use Case Specifications

## UC-01 – Authenticate User

Goal: Allow an authorized user to enter the system and receive access according to their role.

Primary actor(s): Student, Staff, Proctor, HOD, Principal

Trigger: User opens the login page and submits credentials.

Preconditions:

- The user has an account and valid credentials.

- The system is available through a supported web browser.

Main success scenario:

1. The user opens the login interface.

1. The user enters their login credentials.

1. The system validates the credentials.

1. The system identifies the user's role: Student, Staff/Proctor, HOD or Principal.

1. The system establishes an authenticated session.

1. The system displays the dashboard and functions permitted for that role.

Alternative / exception flows:

1. If credentials are invalid, the system rejects the login and displays an appropriate error message.

1. If the account is unauthorized or inactive, access is denied. The exact account lifecycle rules are not specified in the SRS.

1. If the user attempts to access a function outside their role permissions, the system denies the request.

Postconditions:

- The user is authenticated and shown the appropriate role-based dashboard, or access is denied.

- The system records/maintains the identity and role needed for subsequent authorization.

Applicable business rules:

- Every user must have valid credentials.

- Each user has a role determining permissions.

- Proctors use staff credentials.

- Only one Principal account is maintained.

- Passwords must be stored using secure password hashing; credentials must not be stored in plain text.

## UC-02 – Submit Student Complaint

Goal: Allow a student to register an academic, department-related or college-level complaint.

Primary actor(s): Student; AI Module (supporting actor)

Trigger: Student selects the option to register a new complaint.

Preconditions:

- Student is successfully logged in.

- Student has the required complaint information.

- For an academic complaint, the student has a current Proctor assignment.

Main success scenario:

1. The student opens the complaint registration form.

1. The student selects one complaint type: Academic-related, Department-related or College-level.

1. The student enters a complaint title and detailed description.

1. The student optionally attaches supporting image(s) through UC-04.

1. The student submits the complaint.

1. The system validates required fields and stores the complaint with a unique Complaint ID, complainant ID/role and submission date/time.

1. The system sends the complaint description for AI classification and seriousness assessment (UC-05).

1. The system determines the responsible authority using the category and applicable routing rules (UC-06).

1. The system records the initial priority returned by the AI module (UC-07).

1. The system sets and stores the complaint status as Pending, unless a different initial status is explicitly defined later.

1. The system displays a submission confirmation and complaint reference to the student.

Alternative / exception flows:

1. If required details are missing, the system asks the student to correct the form and does not create an incomplete complaint.

1. If no current Proctor assignment exists for an academic complaint, the system cannot route it as specified. The SRS requires a current assignment but does not define whether the student is blocked, shown an error, or sent to an administrator; this behaviour needs confirmation.

1. If AI classification fails, the SRS does not specify a fallback category or manual-review path; the system should report the processing issue and retain the submitted information without falsely claiming successful classification.

1. If image upload fails, the system should indicate the failure; the complaint may be submitted without the image only if the user chooses to continue.

Postconditions:

- A complaint record is created and available for authorized tracking.

- The complaint has a category, assigned authority, initial priority and status once the corresponding processing succeeds.

- The student can view the complaint and communicate about it.

Applicable business rules:

- Department-related student complaints route to the respective HOD.

- Academic-related student complaints route only to the student's currently assigned Proctor; students cannot select another Proctor.

- College-level student complaints route to the Principal.

- Students can view and communicate about their own complaints.

- Every complaint has a status.

## UC-03 – Submit Staff Complaint

Goal: Allow a staff member to register a complaint related to students or another relevant issue.

Primary actor(s): Staff; AI Module (supporting actor)

Trigger: Staff member selects the complaint registration option.

Preconditions:

- Staff member is successfully logged in.

- Staff member has the complaint details.

Main success scenario:

1. The staff member opens the complaint form.

1. The staff member enters the complaint title and detailed description and supplies any required details.

1. The staff member optionally uploads supporting image(s) through UC-04.

1. The staff member submits the complaint.

1. The system validates the entered information and stores the complaint with complainant ID, complainant role, submission date/time and a unique Complaint ID.

1. The system sends the description to the AI module for category and seriousness analysis (UC-05).

1. The system determines the appropriate authority according to the nature of the staff complaint (UC-06).

1. The system records the AI-generated initial priority (UC-07).

1. The system confirms successful submission and makes the complaint available to the staff member for tracking.

Alternative / exception flows:

1. If required information is missing, the system asks the staff member to correct it.

1. If AI processing fails, the system indicates that classification/priority could not be completed; the SRS does not define the fallback workflow.

1. If the appropriate authority cannot be determined, the system should not silently assign an arbitrary authority; the staff-complaint routing rule requires further specification.

Postconditions:

- The staff complaint is stored and can be viewed by its submitter.

- The complaint is assigned to an appropriate authority once routing is determined.

- The staff member can track its status and communicate with the concerned authority.

Applicable business rules:

- Staff may submit complaints related to students or other relevant issues.

- Staff complaints are routed according to the nature of the complaint.

- Staff can view their own complaints and communicate with the concerned authority.

Specification note:

- The SRS does not enumerate staff complaint categories, exact routing destinations, or whether staff can submit all three student complaint categories. These details must be agreed before implementation.

## UC-04 – Upload Complaint Image

Goal: Attach an image to a complaint to help explain the reported issue.

Primary actor(s): Student or Staff (and Proctor acting as a staff member, if applicable)

Trigger: User selects an image attachment while creating a complaint.

Preconditions:

- User is authenticated.

- A complaint form is being completed or an existing complaint workflow permits attachment upload.

- The selected file is available on the user's device.

Main success scenario:

1. The user selects the image-upload control.

1. The user chooses an image from the device or camera-supported source.

1. The system receives the file and checks that it can be accepted.

1. The system stores the file or its storage reference.

1. The system stores attachment metadata: Attachment ID, Complaint ID, file name, file type, storage reference and upload date/time.

1. The system shows the uploaded image as an attachment to the complaint.

Alternative / exception flows:

1. If the file cannot be uploaded, the system displays an error and allows the user to retry.

1. If the file type or size is unsupported, the system rejects the file. The permitted file types and maximum size are not defined in the SRS.

1. If the complaint has not yet been created, the system temporarily associates the attachment with the complaint-submission process; exact temporary-storage behaviour is an implementation detail.

Postconditions:

- The image and its metadata are associated with the relevant complaint.

- Authorized users can retrieve the attachment as part of the complaint details.

Applicable business rules:

- Students and staff can upload relevant images.

- The system must maintain attachment metadata.

- Access to complaint information and attachments is restricted according to user permissions.

## UC-05 – Classify Complaint Using AI

Goal: Identify the complaint category and seriousness from the submitted complaint description.

Primary actor(s): AI Module; Backend (initiating/supporting actor)

Trigger: Backend submits a newly registered complaint description to the AI module.

Preconditions:

- A complaint description has been submitted and stored.

- The AI module is available to receive the description.

Main success scenario:

1. The backend sends the complaint description and the context required for analysis to the AI module.

1. The AI module analyzes the complaint text.

1. The AI module identifies the appropriate category, such as academic-related, department-related or college-level, where applicable.

1. The AI module assesses the seriousness of the complaint.

1. The AI module returns the identified category and seriousness to the backend.

1. The backend stores the AI-related results against the complaint.

Alternative / exception flows:

1. If the AI module does not respond or returns an unusable result, the backend records/communicates the processing failure; the SRS does not define automatic retry or manual classification.

1. If the AI category conflicts with a category selected by the student, the SRS does not specify whether the AI result overrides the user's selection, flags a mismatch, or requests review.

1. If the complaint is from staff, the exact category taxonomy and AI-to-authority mapping require clarification.

Postconditions:

- The complaint record contains the AI-identified category and seriousness when processing succeeds.

- The results are available for routing and priority assessment.

Applicable business rules:

- AI identifies category and seriousness.

- AI results are returned to the backend.

- The backend uses AI results to support routing and priority assignment.

Specification note:

- The student interface says students select a complaint type, while the functional requirement says AI identifies the appropriate category. The SRS does not define which value is authoritative if the selected and AI-identified categories differ.

## UC-06 – Route Complaint to Responsible Authority

Goal: Assign a complaint to the authority responsible for handling it.

Primary actor(s): Backend; Student/Staff as complaint submitter; Proctor, HOD or Principal as recipient

Trigger: Complaint category and relevant submitter/department/assignment details are available.

Preconditions:

- Complaint has been registered.

- The complaint category and the information needed to identify the responsible authority are available.

- For an academic complaint from a student, the student's current Proctor assignment exists.

Main success scenario:

1. The backend reads the complaint category and submitter details.

1. For a student department-related complaint, the system identifies the HOD for the student's respective department.

1. For a student academic-related complaint, the system retrieves the student's currently assigned Proctor.

1. For a student college-level complaint, the system identifies the single Principal account.

1. For a staff complaint, the system determines the appropriate authority according to the nature of the complaint, subject to the routing rules configured for staff complaints.

1. The system records the assigned authority against the complaint.

1. The complaint appears in the authorized recipient's complaint view.

Alternative / exception flows:

1. If a student academic complaint has no current Proctor assignment, routing cannot be completed under the stated rule; the handling path must be defined.

1. If a department has no configured HOD, or the Principal account is unavailable, the SRS does not define a fallback authority.

1. If a staff complaint has an unclear nature or no mapping, the system requires a defined manual or administrative routing process; this is not specified.

Postconditions:

- The complaint is assigned to the authority prescribed by the routing rules.

- The assigned authority can access the complaint subject to authorization.

Applicable business rules:

- Department-related student complaints go to the respective HOD.

- Academic-related student complaints go only to the currently assigned Proctor.

- College-level student complaints go to the Principal.

- Staff complaints go to the appropriate authority according to complaint nature.

- Users cannot access complaints outside their permitted responsibilities.

## UC-07 – Assess and Reassess Complaint Priority

Goal: Set an initial priority based on seriousness and periodically raise the priority of unresolved complaints when warranted by seriousness and elapsed time.

Primary actor(s): AI Module; Backend / scheduled system process

Trigger: New complaint is classified, or a periodic reassessment cycle is initiated.

Preconditions:

- Complaint is registered.

- Seriousness information is available or can be assessed.

- For periodic reassessment, the complaint is not Resolved.

Main success scenario:

1. For a new complaint, the AI module assesses complaint seriousness.

1. The AI module returns an initial priority to the backend.

1. The backend stores the initial and current priority and the assessment date/time.

1. At a later reassessment cycle, the system identifies unresolved complaints.

1. The AI module/system considers seriousness and elapsed time since submission.

1. The system updates current priority when reassessment warrants a change.

1. The system records the new priority and assessment date/time.

1. The system does not continue escalating the priority of a Resolved complaint.

Alternative / exception flows:

1. A newly submitted serious complaint may receive a higher priority than an older complaint of lower seriousness.

1. If seriousness or elapsed-time data is unavailable, the SRS does not define the fallback calculation.

1. If a complaint is Resolved before a scheduled reassessment, it is excluded from further priority escalation.

Postconditions:

- Initial priority and current priority are stored.

- Unresolved complaints may receive updated priorities based on seriousness and elapsed time.

- Resolved complaints do not receive further priority escalation.

Applicable business rules:

- Initial priority is based on seriousness.

- Unresolved complaints are periodically reassessed using seriousness and elapsed time.

- A serious new complaint can outrank an older less-serious complaint.

- Resolved complaints do not continue to escalate.

Specification note:

- The SRS does not define priority labels (for example, High/Medium/Low), scoring formula, reassessment interval, thresholds, tie-breaking, or whether an authority can manually override AI priority. These must be specified.

## UC-08 – View and Track Complaint

Goal: Allow users to see complaint details and progress only when they are authorized to access the complaint.

Primary actor(s): Student, Staff, Proctor, HOD, Principal

Trigger: User opens the complaint list or selects a complaint reference.

Preconditions:

- User is authenticated.

- The complaint exists.

- The user has permission to access the complaint.

Main success scenario:

1. The user opens the complaint dashboard or complaint list.

1. The system retrieves only complaints permitted for the user's role and relationship to the complaint.

1. The system displays relevant details, including complaint ID, title/description, category, assigned authority, priority and current status, where available.

1. The user selects a complaint to view its detailed information and permitted attachments/messages.

1. The system displays the latest status and relevant history.

Alternative / exception flows:

1. If the complaint does not exist, the system displays an appropriate message.

1. If the user is not authorized, the system denies access without exposing restricted complaint details.

1. If no complaints are available to the user, the system displays an empty-state message.

Postconditions:

- The user views only authorized complaint information.

- No complaint data is disclosed to an unauthorized user.

Applicable business rules:

- Students view and communicate about their own complaints.

- Staff view their submitted complaints.

- Proctors access academic complaints belonging to currently assigned students.

- HODs access complaints assigned or forwarded to them.

- Principal accesses only complaints assigned or forwarded to them, including escalated complaints.

- Principal cannot view complaints assigned exclusively to Proctors or HODs.

## UC-09 – Manage Complaint Status

Goal: Maintain the current progress state of a complaint.

Primary actor(s): Authorized handling authority: Proctor, HOD or Principal, according to assignment; Backend

Trigger: An authorized authority reviews a complaint and needs to update its progress.

Preconditions:

- User is authenticated.

- The complaint is assigned or forwarded to the user, or is otherwise within the user's permitted handling responsibility.

- The complaint exists and is not already Resolved if a further status change is being attempted.

Main success scenario:

1. The authority opens an accessible complaint.

1. The authority reviews complaint details and current status.

1. The authority selects an allowed status: Pending, In Progress or Resolved.

1. The system validates the user's permission and the selected status.

1. The system updates the current status and records the status update date/time.

1. The updated status is displayed to users authorized to view the complaint.

Alternative / exception flows:

1. If the user lacks permission, the update is rejected.

1. If an unsupported status is selected, the system rejects the value.

1. If a complaint is already Resolved, further priority escalation is prohibited. The SRS does not explicitly define whether status can later be reopened.

Postconditions:

- The complaint's current status is updated and the update time is stored.

- Authorized users can see the latest status.

Applicable business rules:

- Every complaint has a status.

- Supported statuses are Pending, In Progress and Resolved.

- Status is updated as the complaint progresses.

- Resolved complaints are excluded from further priority escalation.

Specification note:

- The SRS does not explicitly name which authority roles can change status, though Proctors can update relevant complaint information and authorities handle assigned complaints. Confirm whether HODs and Principal may directly change status and whether reopening is allowed.

## UC-10 – Exchange Complaint Messages

Goal: Allow a complainant and the concerned authority to communicate about a complaint.

Primary actor(s): Student, Staff, Proctor, HOD, Principal (only where authorized)

Trigger: An authorized user opens the message area for a complaint.

Preconditions:

- User is authenticated.

- The complaint exists.

- The user is authorized to view and communicate regarding the complaint.

Main success scenario:

1. The user opens the communication section of a complaint.

1. The system retrieves the messages the user is permitted to view.

1. The user enters a message and selects/sends it to the concerned participant or authority as supported by the complaint workflow.

1. The system validates the message and recipient permissions.

1. The system stores the message with Message ID, Complaint ID, Sender ID, Receiver ID, message content and date/time.

1. The system makes the message available to the authorized recipient.

1. The recipient opens the complaint and views the message and may send a response.

Alternative / exception flows:

1. If the user is not authorized for the complaint, messaging is denied.

1. If the recipient is not a participant or concerned authority for the complaint, the system rejects the send action.

1. If message delivery or storage fails, the system displays an error and does not falsely indicate successful sending.

Postconditions:

- The message is stored and associated with the complaint.

- Authorized participants can view the conversation history.

Applicable business rules:

- Students and staff can communicate with the concerned authority.

- Authorities can communicate regarding complaints within their access scope.

- Message records include sender, receiver, complaint, content and timestamp.

## UC-11 – Manage Proctor–Student Assignment

Goal: Allow a Proctor to add or remove students from their currently assigned student list while preserving the one-active-Proctor rule.

Primary actor(s): Proctor

Trigger: Proctor opens the assigned-students management section.

Preconditions:

- Proctor is authenticated using staff credentials.

- The logged-in staff account has the Proctor role.

Main success scenario:

1. The Proctor opens the assigned-students list.

1. The system displays students currently assigned to that Proctor.

1. To add a student, the Proctor searches for or identifies the student and selects Add.

1. The system checks whether the student already has an active Proctor assignment.

1. If no active assignment exists, the system creates the assignment and updates the current assigned Proctor ID.

1. To remove a student, the Proctor selects the student and chooses Remove.

1. The system ends/removes the current assignment without deleting the student's existing complaints or complaint history.

1. The system refreshes the assigned-students list.

Alternative / exception flows:

1. If the student is already assigned to another Proctor, the system prevents a second simultaneous active assignment.

1. If the student cannot be identified, the system reports that the student record was not found.

1. If the Proctor attempts to manage a student outside the permitted operation, the system denies the action.

Postconditions:

- The current Proctor–student relationship is updated.

- Each student has no more than one active Proctor assignment.

- Previous complaint records remain available according to complaint access and history rules.

Applicable business rules:

- One student can have only one Proctor at a time.

- A Proctor can have multiple students.

- Proctors can add and remove students.

- Removing a student does not delete previous complaints or complaint history.

- A current assignment is required for routing student academic complaints.

## UC-12 – View and Handle Assigned Academic Complaint

Goal: Allow a Proctor to view and handle academic complaints submitted by students currently assigned to that Proctor.

Primary actor(s): Proctor

Trigger: An academic complaint is routed to the student's currently assigned Proctor.

Preconditions:

- Proctor is authenticated.

- The complaint is academic-related and belongs to a currently assigned student.

- The complaint is assigned to the Proctor.

Main success scenario:

1. The Proctor opens the academic complaints section.

1. The system retrieves academic complaints belonging to the Proctor's currently assigned students and within the Proctor's access scope.

1. The Proctor selects a complaint.

1. The system displays complaint details, AI-assigned priority, current status, attachments and relevant communication history.

1. The Proctor reviews the complaint and updates relevant information as permitted.

1. The Proctor communicates with the student regarding the complaint.

1. The Proctor may forward the matter where the applicable escalation process permits it.

Alternative / exception flows:

1. If the student is no longer currently assigned to the Proctor, access to the complaint must follow the system's authorization rules; the SRS does not specify whether the former Proctor retains read-only access.

1. If the complaint was assigned to another authority, the Proctor cannot access it unless the authorization rules permit it.

1. If the complaint is not academic-related, it is not included in this Proctor academic-complaint workflow.

Postconditions:

- The Proctor has handled or updated the complaint within the permitted scope.

- Messages and updates are retained in the complaint history.

Applicable business rules:

- Proctors can access academic complaints of currently assigned students.

- Academic complaints are routed only to the current Proctor.

- Proctors can view complaint details, update relevant information and communicate.

- Removing a student does not delete earlier complaint history.

## UC-13 – View and Handle Department Complaint

Goal: Allow an HOD to view and communicate about department-related complaints assigned to them.

Primary actor(s): HOD

Trigger: A department-related complaint is routed to the respective HOD, or a complaint is forwarded to the HOD.

Preconditions:

- HOD is authenticated.

- The complaint is assigned or forwarded to the HOD.

- The complaint falls within the HOD's authorized access scope.

Main success scenario:

1. The HOD opens the department complaints dashboard.

1. The system retrieves complaints assigned or forwarded to that HOD.

1. The HOD selects a complaint.

1. The system displays complaint details, priority, current status, attachments and relevant communication history.

1. The HOD reviews the complaint.

1. The HOD communicates regarding the complaint with authorized participants.

1. If required, the HOD forwards/escalates the complaint to the Principal through UC-15.

1. The system retains the complaint and communication history.

Alternative / exception flows:

1. If a complaint is assigned to another HOD, access is denied unless it has been forwarded to the current HOD.

1. If the complaint is not assigned or forwarded to the HOD, it is not displayed.

1. If the HOD attempts to access a Proctor-only complaint, access is denied unless the complaint is formally forwarded.

Postconditions:

- The HOD can view and communicate about complaints within the HOD's scope.

- Any forwarding action is recorded in escalation history.

Applicable business rules:

- HODs access department-related complaints assigned to them.

- HODs can view and communicate regarding matters forwarded/escalated to the Principal.

- Access is restricted by assignment and authorization.

## UC-14 – View and Handle Principal-Assigned Complaint

Goal: Allow the single Principal account to view and communicate about complaints specifically assigned or forwarded to the Principal.

Primary actor(s): Principal

Trigger: A complaint is routed to the Principal or forwarded/escalated to the Principal.

Preconditions:

- The single Principal account is authenticated.

- The complaint is assigned or forwarded to the Principal.

Main success scenario:

1. The Principal opens the Principal dashboard.

1. The system retrieves only complaints assigned or forwarded to the Principal, including escalated complaints.

1. The Principal selects a complaint.

1. The system displays complaint details, priority, current status, attachments and relevant communication history.

1. The Principal reviews the complaint.

1. The Principal communicates regarding the complaint with authorized participants.

1. The system stores messages and any permitted updates.

Alternative / exception flows:

1. If a complaint is assigned exclusively to a Proctor or HOD and has not been forwarded to the Principal, it is not displayed and access is denied.

1. If the complaint is not assigned or forwarded to the Principal, direct access is denied.

1. A second Principal account cannot be created because the system must maintain only one Principal account.

Postconditions:

- The Principal views and communicates only about complaints within the Principal's assigned/forwarded scope.

- The system preserves the restriction against accessing complaints assigned exclusively to other authorities.

Applicable business rules:

- Only one Principal account exists.

- Principal can view complaints assigned or forwarded to them, including escalated complaints.

- Principal cannot access complaints assigned exclusively to Proctors or HODs.

## UC-15 – Forward or Escalate Complaint

Goal: Transfer a complaint or raise it to another authority when further handling is required.

Primary actor(s): Proctor or HOD, as applicable; receiving HOD or Principal

Trigger: An authorized authority decides that a complaint should be forwarded or escalated.

Preconditions:

- The actor is authenticated.

- The actor has access to the complaint.

- A valid receiving authority is available.

- The forwarding action is permitted for the actor and complaint type.

Main success scenario:

1. The authority opens the complaint.

1. The authority selects the forward/escalate action.

1. The authority selects the next authority where the workflow permits it and provides any required forwarding context.

1. The system validates that the actor is permitted to forward the complaint and that the destination is valid.

1. The system records an escalation entry with Escalation ID, Complaint ID, Previous Authority ID, New Authority ID and escalation date/time.

1. The system updates the complaint's assigned authority to the new authority, if forwarding means reassignment under the configured workflow.

1. The complaint becomes visible to the receiving authority under its permissions.

1. The previous authority's access follows the configured authorization rule.

Alternative / exception flows:

1. If the destination authority is invalid or unavailable, the system rejects the forwarding action.

1. If the actor does not have forwarding permission, the system denies the action.

1. If a complaint is not formally forwarded to the Principal, the Principal cannot view it merely because it exists in the system.

Postconditions:

- A forwarding/escalation record is stored.

- The complaint is available to the receiving authority if successfully assigned/forwarded.

- The complaint history preserves the authority transition.

Applicable business rules:

- The SRS gives Proctor-to-HOD and HOD-to-Principal as examples of escalation.

- HODs can forward/escalate complaints to the Principal where required.

- Principal sees complaints only after they are assigned or forwarded to the Principal.

Specification note:

- The exact escalation chain, whether Proctors may escalate directly only to HODs, whether HOD-to-Principal is the only route, required reason/remarks, return/reassignment behaviour, and former-authority access after forwarding are not fully specified.

## UC-16 – View Complaint History

Goal: Maintain and display the record of complaint details, status updates, messages and authority forwarding.

Primary actor(s): Student, Staff, Proctor, HOD, Principal (within authorized access)

Trigger: An authorized user opens the history or activity section of a complaint.

Preconditions:

- The complaint exists.

- The user is authenticated and authorized to access the complaint.

Main success scenario:

1. The user opens the complaint history section.

1. The system retrieves stored complaint details and relevant events.

1. The system displays status changes and their timestamps.

1. The system displays communication history permitted for the user.

1. The system displays forwarding/escalation events and authority transitions where permitted.

1. The system displays attachment information associated with the complaint.

Alternative / exception flows:

1. If the user is not authorized, history access is denied.

1. If no event has occurred beyond complaint creation, the system displays the available record without inventing events.

1. If a record is unavailable due to a system error, the system reports that the history could not be retrieved.

Postconditions:

- The user sees the available complaint history within their permission scope.

- The system retains the historical record for future reference.

Applicable business rules:

- Complaint history includes complaint details, status updates and communication history.

- Escalation information is maintained when a complaint is forwarded.

- Removing a student from a Proctor list does not delete the student's previous complaints or history.

# 7. Use Case Traceability to Functional Requirements

| Functional requirement | Related use cases |
| --- | --- |
| FR-01 User Authentication | UC-01 |
| FR-02 Complaint Registration | UC-02, UC-03, UC-04 |
| FR-03 AI-Based Complaint Classification | UC-05 |
| FR-04 Automatic Complaint Routing | UC-06 |
| FR-05 Proctor Student Assignment Management | UC-11 |
| FR-06 Assignment-Based Academic Complaint Routing | UC-06, UC-12 |
| FR-07 AI-Based Complaint Prioritization | UC-07 |
| FR-08 Complaint Status Management | UC-09 |
| FR-09 Complaint Tracking | UC-08 |
| FR-10 Communication | UC-10 |
| FR-11 Complaint Escalation | UC-15 |
| FR-12 Complaint History | UC-16 |
| FR-13 Principal Complaint Access | UC-14, UC-08, UC-15 |

# 8. Data Used Across the Use Cases

| Data entity / record | Key fields stated in the SRS | Use cases using the data |
| --- | --- | --- |
| Student | Student ID/USN, name, department, login credentials, current assigned Proctor ID | UC-01, UC-02, UC-06, UC-11, UC-12 |
| Staff | Staff ID, name, department, designation, staff category, login credentials | UC-01, UC-03, UC-06, UC-13 |
| Proctor–Student Assignment | Proctor ID, Student ID/USN | UC-06, UC-11, UC-12 |
| Principal | Principal ID, name, login credentials; one account only | UC-01, UC-06, UC-14 |
| Complaint | Complaint ID, complainant ID/role, title, description, category, submission date/time, assigned authority, current status | UC-02, UC-03, UC-05 to UC-16 |
| AI assessment | Identified category, seriousness, initial/current priority, assessment date/time, elapsed time | UC-05, UC-06, UC-07, UC-08, UC-12 to UC-14 |
| Message | Message ID, Complaint ID, Sender ID, Receiver ID, content, date/time | UC-10, UC-12 to UC-16 |
| Status record | Complaint ID, current status, status update date/time | UC-08, UC-09, UC-16 |
| Escalation | Escalation ID, Complaint ID, previous authority ID, new authority ID, escalation date/time | UC-15, UC-16 |
| Attachment | Attachment ID, Complaint ID, file name/type, storage reference, upload date/time | UC-04, UC-08, UC-12 to UC-14, UC-16 |

# 9. Important Business Rules Applied to the Use Cases

1. Every user must authenticate, and the user's role determines the functions and records they can access.

1. A Proctor is a staff member but not every staff member is a Proctor. Proctors log in with staff credentials.

1. The system maintains only one Principal account.

1. Each student may have only one active Proctor at a time; one Proctor may have multiple students.

1. An academic complaint submitted by a student is routed only to the student's currently assigned Proctor. The student cannot choose another Proctor.

1. Department-related student complaints are routed to the respective HOD.

1. College-level student complaints are routed to the Principal.

1. Staff complaints are routed according to their nature; the precise mapping is not specified in the SRS.

1. Students can access and communicate about their own complaints. Authorities can access complaints assigned or forwarded to them, subject to role-specific rules.

1. The Principal can access only complaints assigned or forwarded to the Principal and cannot access complaints assigned exclusively to Proctors or HODs.

1. Initial priority is based on seriousness. Unresolved complaints are periodically reassessed using seriousness and elapsed time.

1. A serious new complaint may have higher priority than an older, less-serious complaint.

1. Resolved complaints do not continue to receive priority escalation.

1. Supported complaint statuses are Pending, In Progress and Resolved.

1. Removing a student from a Proctor's assigned list does not delete previous complaints or complaint history.

# 10. Validation and Exception Scenarios

| Scenario | Expected system behaviour supported by the SRS / open point |
| --- | --- |
| Invalid login credentials | Deny access and show an appropriate error. Exact lockout policy is not specified. |
| Unauthorized complaint access | Deny access; do not expose restricted complaint details. |
| Academic complaint with no current Proctor | The stated routing precondition is not met. Define whether submission is blocked or sent for administrative correction. |
| Student already assigned to another Proctor | Prevent two simultaneous active Proctor assignments. |
| Student removed from Proctor list | End current assignment without deleting old complaints/history. |
| AI classification failure | SRS does not define fallback/manual review. Decide whether to retry, queue, or permit manual classification. |
| AI category differs from student-selected type | SRS does not define precedence. Define whether user selection or AI result controls routing. |
| Staff complaint routing unclear | Route according to nature, but the actual category-to-authority mapping must be configured and documented. |
| Attachment upload failure | Display an error and permit retry; allowed file formats and size limits need definition. |
| Escalation to invalid destination | Reject forwarding and preserve the existing assignment. |
| Principal opens Proctor/HOD-only complaint | Deny access unless it has been formally assigned or forwarded to the Principal. |
| Resolved complaint enters priority reassessment | Do not escalate its priority further. |

# 11. Clarifications Required Before Final Design

The following points are not fully determined by the supplied SRS. They should be discussed with the project guide or stakeholders and added to the SRS before implementation. They are intentionally not treated as confirmed system behaviour in this document.

1. Staff complaint categories and routing: What types of complaints can staff submit, and which authority receives each type?

1. Category precedence: Students select Academic-related, Department-related or College-level, while AI also identifies a category. Which value determines routing if the two differ?

1. AI failure handling: Should a complaint remain pending classification, be retried, or be assigned for manual review if the AI module fails?

1. Priority scale and algorithm: What priority labels or numeric scores are used? What formula combines seriousness and elapsed time? How often does reassessment run?

1. Priority overrides: Can a Proctor, HOD or Principal manually change an AI-generated priority? If yes, should the system retain both AI and manually adjusted values?

1. Initial status: Is every newly submitted complaint always Pending?

1. Status permissions: Which roles can change status? Can a complaint marked Resolved be reopened?

1. Escalation permissions and path: Can a Proctor forward only to an HOD? Can an HOD forward only to the Principal? Can an authority send a complaint back to the previous authority?

1. Escalation details: Is a reason/comment mandatory? Does forwarding change the assigned authority immediately? Does the previous authority retain read-only access?

1. Proctor reassignment: When a student is moved from one Proctor to another, which Proctor can access older academic complaints?

1. Attachment constraints: Which file types, maximum file size and maximum number of images are permitted?

1. Messaging rules: Can users message only the assigned authority, or can multiple authorities participate in a complaint conversation? Are read receipts or notifications required?

1. Notifications: The SRS mentions confirmation/error messages and messaging, but does not specify email, SMS, push or in-app notifications for new assignments, messages or escalations.

1. Complaint editing/deletion: Can a complainant edit or withdraw a complaint after submission? The SRS does not specify this.

1. Administrative configuration: Who creates user accounts, departments, HOD mappings, the Principal account and Proctor assignments initially? The SRS does not define a separate administrator actor.

# 12. Suggested Use Case Diagram Structure

For drawing the UML use case diagram in a tool such as draw.io, Visual Paradigm or StarUML, use one system boundary labelled “AI-Based College Complaint Management System” and place these actors outside it: Student, Staff, Proctor, HOD, Principal and AI Module.

Place the use cases inside the boundary: Authenticate User; Submit Student Complaint; Submit Staff Complaint; Upload Complaint Image; Classify Complaint Using AI; Route Complaint; Assess/Reassess Priority; View/Track Complaint; Manage Complaint Status; Exchange Messages; Manage Proctor–Student Assignment; Handle Academic Complaint; Handle Department Complaint; Handle Principal Complaint; Forward/Escalate Complaint; View Complaint History.

- Connect Student to Authenticate User, Submit Student Complaint, Upload Complaint Image, View/Track Complaint, Exchange Messages and View Complaint History.

- Connect Staff to Authenticate User, Submit Staff Complaint, Upload Complaint Image, View/Track Complaint, Exchange Messages and View Complaint History.

- Connect Proctor to Authenticate User, Manage Proctor–Student Assignment, Handle Academic Complaint, Exchange Messages, Manage Complaint Status and (if confirmed) Forward/Escalate Complaint.

- Connect HOD to Authenticate User, Handle Department Complaint, Exchange Messages, Manage Complaint Status and Forward/Escalate Complaint.

- Connect Principal to Authenticate User, Handle Principal Complaint, Exchange Messages and any status-update action confirmed by the stakeholders.

- Connect AI Module to Classify Complaint Using AI and Assess/Reassess Priority. The backend invokes routing using the category and assignment data.

Optional UML relationships: Submit Student Complaint may include Upload Complaint Image when an image is attached, and the complaint-processing workflow includes AI classification, routing and initial priority assessment. Treat these as include relationships only if those steps are mandatory in the final design; image upload is optional.

# 13. Conclusion

The use cases provide a role-based description of the AI-Based College Complaint Management System and map directly to the functional requirements in the supplied SRS. They cover complaint submission, AI processing, authority routing, prioritization, status tracking, communication, Proctor–student assignment, escalation and history. The clarification list identifies decisions that should be finalized before detailed database design, API design and implementation.
